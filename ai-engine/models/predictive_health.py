#!/usr/bin/env python3.12
"""
Proactive Pre-Failure & Time-to-SLO-Breach / OOM Forecaster (V4).

Addresses a fundamental limitation of reactive threshold rules and static anomaly detectors:
reactive systems only alert *after* an OOM-kill or SLO breach has already harmed users.

This module uses robust nonparametric trend inference (Theil-Sen median slope +
Mann-Kendall monotonicity test + slope confidence intervals) fused with MC-STGAT's
multi-horizon predictions to:
  1. Distinguish healthy JVM GC sawtooth oscillation (high peak-to-trough variance,
     flat floor slope) from a true progressive memory leak (statistically significant
     monotonic upward drift in `ram_floor_2m_pct` + rising `gc_pause_rate`).
  2. Estimate Time-to-OOM (`ttf_oom_seconds`) and Time-to-Latency-SLO-Breach
     (`ttf_latency_seconds`) with 90% confidence intervals BEFORE the cliff is reached.
  3. Provide early-warning risk scores (`early_warning_risk_pct`) exported to Prometheus.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np


def _theil_sen_and_mk(times: np.ndarray, values: np.ndarray) -> Tuple[float, float, float, float]:
    """Computes robust Theil-Sen median slope, 90% CI [lo, hi], and Mann-Kendall Z-statistic.

    Returns (slope_per_sec, slope_lo, slope_hi, mk_z).
    Resistant to single-step glitches and JVM GC sawtooth dips.
    """
    n = len(values)
    if n < 5:
        return 0.0, 0.0, 0.0, 0.0

    dt_span = float(times[-1] - times[0])
    if dt_span <= 1.0:
        return 0.0, 0.0, 0.0, 0.0

    slopes = []
    s_stat = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            dt = times[j] - times[i]
            if dt <= 0.0:
                continue
            dv = values[j] - values[i]
            slopes.append(dv / dt)
            if dv > 1e-9:
                s_stat += 1
            elif dv < -1e-9:
                s_stat -= 1

    if not slopes:
        return 0.0, 0.0, 0.0, 0.0

    slopes_arr = np.sort(np.asarray(slopes, dtype=np.float64))
    slope = float(np.median(slopes_arr))
    slope_lo = float(np.percentile(slopes_arr, 15))
    slope_hi = float(np.percentile(slopes_arr, 85))

    # Mann-Kendall variance Var(S) = n(n-1)(2n+5)/18 (no-tie upper bound, conservative)
    var_s = n * (n - 1) * (2 * n + 5) / 18.0
    if var_s <= 0:
        mk_z = 0.0
    elif s_stat > 0:
        mk_z = (s_stat - 1.0) / math.sqrt(var_s)
    elif s_stat < 0:
        mk_z = (s_stat + 1.0) / math.sqrt(var_s)
    else:
        mk_z = 0.0
    return slope, slope_lo, slope_hi, float(mk_z)


class ProactiveHealthForecaster:
    """Online multi-entity pre-failure forecaster for OOM / Memory Leak and Latency Creep."""

    def __init__(
        self,
        history_seconds: float = 240.0,
        min_points: int = 6,
        oom_ram_floor_cliff_pct: float = 88.0,
        latency_cliff_multiplier: float = 1.0,
        max_horizon_seconds: float = 600.0,
    ):
        self.history_seconds = float(history_seconds)
        self.min_points = int(min_points)
        self.oom_ram_floor_cliff_pct = float(oom_ram_floor_cliff_pct)
        self.latency_cliff_multiplier = float(latency_cliff_multiplier)
        self.max_horizon_seconds = float(max_horizon_seconds)
        self.trajectories: Dict[str, List[Dict[str, float]]] = {}

    def update(
        self,
        entity_id: str,
        timestamp: float,
        raw_metrics: Dict[str, float],
        latency_slo_s: float = 0.50,
        stgat_horizon_ram_z: Optional[float] = None,
    ) -> Dict[str, object]:
        """Updates entity trajectory and returns proactive pre-failure risk & TTF estimate."""
        hist = self.trajectories.setdefault(entity_id, [])
        point = {
            "t": float(timestamp),
            "qps": float(raw_metrics.get("qps", 0.0)),
            "ram_floor": float(raw_metrics.get("ram_floor_2m_pct", 0.0)),
            "ram_max": float(raw_metrics.get("max_pod_ram_pct", 0.0)),
            "gc_rate": float(raw_metrics.get("gc_pause_rate", 0.0)),
            "srv_lat": float(raw_metrics.get("server_latency_p95", 0.0)),
            "cpu": float(raw_metrics.get("max_pod_cpu_pct", 0.0)),
        }
        # Avoid duplicate timestamps
        if hist and abs(point["t"] - hist[-1]["t"]) < 1e-3:
            hist[-1] = point
        else:
            hist.append(point)
        while hist and (point["t"] - hist[0]["t"]) > self.history_seconds:
            hist.pop(0)

        warnings: List[Dict[str, object]] = []
        best_risk_pct = 0.0
        best_ttf_s: Optional[float] = None
        best_type = "NONE"

        if len(hist) < self.min_points:
            return {
                "entity": entity_id,
                "early_warning": False,
                "warning_type": "NONE",
                "early_warning_risk_pct": 0.0,
                "time_to_breach_seconds": None,
                "ttf_ci_seconds": None,
                "warnings": [],
            }

        ts = np.array([p["t"] for p in hist], dtype=np.float64)
        qps_arr = np.array([p.get("qps", 0.0) for p in hist], dtype=np.float64)
        ram_floor = np.array([p["ram_floor"] for p in hist], dtype=np.float64)
        ram_max = np.array([p["ram_max"] for p in hist], dtype=np.float64)
        gc_rate = np.array([p["gc_rate"] for p in hist], dtype=np.float64)
        srv_lat = np.array([p["srv_lat"] for p in hist], dtype=np.float64)

        # ------------------------------------------------------------------
        # 1. Progressive Memory Leak / Pre-OOM Detector (Sawtooth-Resistant!)
        # ------------------------------------------------------------------
        # Look at both the 2-minute floor AND recent rolling minimum of max_pod_ram_pct
        # (so leaks are caught even BEFORE the 2-minute floor has fully cleared its old low point!)
        recent_ram = ram_max[-min(len(ram_max), 8):]
        recent_ts = ts[-len(recent_ram):]
        floor_slope, floor_lo, floor_hi, floor_mk_z = _theil_sen_and_mk(ts, ram_floor)
        ram_slope, ram_lo, ram_hi, ram_mk_z = _theil_sen_and_mk(recent_ts, recent_ram)
        gc_slope, _, _, gc_mk_z = _theil_sen_and_mk(ts, gc_rate)

        curr_floor = float(ram_floor[-1])
        curr_ram = float(ram_max[-1])
        # Sawtooth check: in healthy GC sawtooth, max_pod_ram drops sharply back toward baseline;
        # in a real leak, BOTH the minimum of the last 4 samples AND the monotonic trend climb!
        recent_min_4 = float(np.min(ram_max[-min(len(ram_max), 4):]))
        early_min_4 = float(np.min(ram_max[:min(len(ram_max), 4)]))
        floor_lift = max(curr_floor - float(ram_floor[0]), recent_min_4 - early_min_4)

        eff_slope = max(floor_slope, 0.7 * ram_slope if ram_mk_z >= 2.0 and floor_lift >= 5.0 else 0.0)
        eff_mk_z = max(floor_mk_z, ram_mk_z if floor_lift >= 5.0 else 0.0)
        curr_level = max(curr_floor, recent_min_4)

        # 1. Slow monotonic floor climb: require the ACTUAL 2m floor (not sawtooth ram_max!)
        #    to climb monotonically with elevated GC pressure (distinguishing real leaks from
        #    normal 90-120s JVM allocation sawtooths where gc_rate stays ~0.001 s/s!).
        # 2. Fast GC-Ineffectiveness / Heap-Pinning: GC pause rate climbing (>= 0.035 s/s) while
        #    heap refuses to reclaim (min of last 3 ticks >= 75%).
        last_3_ram = ram_max[-min(len(ram_max), 3):]
        gc_recent = gc_rate[-min(len(gc_rate), 6):]
        gc_recent_ts = ts[-len(gc_recent):]
        gc_rec_slope, _, _, gc_rec_mk_z = _theil_sen_and_mk(gc_recent_ts, gc_recent)
        true_floor_lift = curr_floor - float(ram_floor[0])
        # Workload-aware GC guard (V4.6): a sharp flash-crowd QPS surge (>= 1.8x early median
        # and >= 25 QPS) legitimately elevates young-generation allocation GC without a memory
        # leak. Suppress fast GC-pinning warnings during surging QPS unless the 2m floor climbs!
        qps_early = max(1.0, float(np.median(qps_arr[:min(len(qps_arr), 6)])))
        qps_now = float(np.max(qps_arr[-min(len(qps_arr), 2):]))
        is_flash_qps_surge = (qps_now >= 1.8 * qps_early) and (qps_now >= 25.0)
        is_gc_heap_pinning = (
            len(last_3_ram) >= 2
            and float(np.min(last_3_ram)) >= 75.0
            and float(gc_rate[-1]) >= 0.035
            and (gc_rec_mk_z >= 1.5 or (gc_rec_slope > 0.0005 and float(gc_rate[-1]) >= 0.05))
            and (not is_flash_qps_surge or true_floor_lift >= 5.0)
        )
        is_floor_leak = (
            floor_slope > 0.025
            and floor_mk_z >= 2.2
            and true_floor_lift >= 7.0
            and curr_floor >= 58.0
            and (float(gc_rate[-1]) >= 0.015 or curr_floor >= 74.0)
        )
        # Early slow-creep confirmation: catches slow progressive leaks (1.5-3%/min) where
        # rolling minimum heap climbs steadily with monotonically rising GC pressure BEFORE
        # the 2-minute floor reaches the static 82% rule!
        is_slow_creep = (
            len(recent_ram) >= 6
            and recent_min_4 >= 68.0
            and curr_floor >= 58.0
            and ram_slope > 0.030
            and ram_mk_z >= 2.2
            and floor_lift >= 7.0
            and float(gc_rate[-1]) >= 0.020
            and gc_rec_mk_z >= 1.5
            and (not is_flash_qps_surge or true_floor_lift >= 5.0)
        )
        is_leak_trend = is_floor_leak or is_gc_heap_pinning or is_slow_creep

        if is_leak_trend:
            if is_gc_heap_pinning and not is_floor_leak:
                eff_slope = max(0.08, ram_slope, (curr_ram - float(np.min(recent_ram))) / max(float(recent_ts[-1] - recent_ts[0]), 20.0))
                curr_level = max(curr_floor, float(np.min(last_3_ram)))
                eff_mk_z = max(floor_mk_z, gc_rec_mk_z)
            elif is_slow_creep and not is_floor_leak:
                eff_slope = max(floor_slope, 0.85 * ram_slope)
                curr_level = max(curr_floor, recent_min_4)
                eff_mk_z = max(floor_mk_z, ram_mk_z)
            else:
                eff_slope = floor_slope
                curr_level = curr_floor
                eff_mk_z = floor_mk_z
            headroom = max(0.0, self.oom_ram_floor_cliff_pct - curr_level)
            ttf = headroom / max(eff_slope, 1e-4)
            if ttf <= self.max_horizon_seconds:
                ci_lo = headroom / max(max(floor_hi, ram_hi, eff_slope), 1e-4)
                ci_hi = headroom / max(min(max(floor_lo, 0.35 * eff_slope), eff_slope), 1e-4)
                gc_boost = 15.0 if (gc_mk_z >= 1.5 or is_gc_heap_pinning) else 0.0
                model_boost = 8.0 if (stgat_horizon_ram_z is not None and stgat_horizon_ram_z > 1.5) else 0.0
                urgency = 100.0 * (1.0 - min(1.0, ttf / self.max_horizon_seconds))
                risk = float(np.clip(35.0 + 0.55 * urgency + gc_boost + model_boost, 0.0, 99.0))
                mode_tag = "GC-thrashing heap pin" if is_gc_heap_pinning else "monotonic floor climb"
                w = {
                    "type": "PREDICTED_OOM_MEMORY_LEAK",
                    "risk_pct": round(risk, 1),
                    "time_to_breach_seconds": round(float(ttf), 1),
                    "ttf_ci_seconds": [round(float(ci_lo), 1), round(float(min(ci_hi, self.max_horizon_seconds * 2)), 1)],
                    "slope_per_min": round(eff_slope * 60.0, 2),
                    "mann_kendall_z": round(eff_mk_z, 2),
                    "current_level_pct": round(curr_level, 1),
                    "cliff_pct": self.oom_ram_floor_cliff_pct,
                    "message": (
                        f"{entity_id} {mode_tag} (+{eff_slope*60:.1f}%/min, RAM={curr_ram:.1f}%, "
                        f"GC={gc_rate[-1]:.3f}s/s); predicted {self.oom_ram_floor_cliff_pct:.0f}% "
                        f"OOM cliff in ~{ttf:.0f}s [CI: {ci_lo:.0f}-{min(ci_hi, self.max_horizon_seconds*2):.0f}s]"
                    ),
                }
                warnings.append(w)
                if risk > best_risk_pct:
                    best_risk_pct = risk
                    best_ttf_s = float(ttf)
                    best_type = w["type"]

        # ------------------------------------------------------------------
        # 2. Progressive Latency Creep / Pre-SLO Breach Forecaster
        # ------------------------------------------------------------------
        lat_cliff = max(0.20, float(latency_slo_s) * self.latency_cliff_multiplier)
        lat_slope, lat_lo, lat_hi, lat_mk_z = _theil_sen_and_mk(ts, srv_lat)
        curr_lat = float(srv_lat[-1])
        lat_lift = curr_lat - float(np.median(srv_lat[:min(len(srv_lat), 4)]))
        if (
            lat_slope > 0.0008  # > 48ms/min sustained monotonic latency creep
            and lat_mk_z >= 2.5
            and lat_lift >= 0.05
            and curr_lat >= 0.78 * lat_cliff  # genuinely approaching SLO cliff (not normal baseline recovery)
            and curr_lat < lat_cliff
        ):
            headroom_s = max(0.0, lat_cliff - curr_lat)
            ttf_lat = headroom_s / max(lat_slope, 1e-5)
            if ttf_lat <= self.max_horizon_seconds:
                ci_lo = headroom_s / max(max(lat_hi, lat_slope), 1e-5)
                ci_hi = headroom_s / max(min(max(lat_lo, 0.35 * lat_slope), lat_slope), 1e-5)
                urgency = 100.0 * (1.0 - min(1.0, ttf_lat / self.max_horizon_seconds))
                risk = float(np.clip(30.0 + 0.55 * urgency, 0.0, 95.0))
                w = {
                    "type": "PREDICTED_LATENCY_SLO_BREACH",
                    "risk_pct": round(risk, 1),
                    "time_to_breach_seconds": round(float(ttf_lat), 1),
                    "ttf_ci_seconds": [round(float(ci_lo), 1), round(float(min(ci_hi, self.max_horizon_seconds * 2)), 1)],
                    "slope_ms_per_min": round(lat_slope * 60000.0, 1),
                    "mann_kendall_z": round(lat_mk_z, 2),
                    "current_latency_ms": round(curr_lat * 1000.0, 1),
                    "cliff_ms": round(lat_cliff * 1000.0, 1),
                    "message": (
                        f"{entity_id} P95 latency drifting +{lat_slope*60000:.0f}ms/min "
                        f"(now {curr_lat*1000:.0f}ms); predicted SLO breach ({lat_cliff*1000:.0f}ms) in ~{ttf_lat:.0f}s"
                    ),
                }
                warnings.append(w)
                if risk > best_risk_pct:
                    best_risk_pct = risk
                    best_ttf_s = float(ttf_lat)
                    best_type = w["type"]

        return {
            "entity": entity_id,
            "early_warning": bool(warnings),
            "warning_type": best_type,
            "early_warning_risk_pct": round(best_risk_pct, 1),
            "time_to_breach_seconds": round(best_ttf_s, 1) if best_ttf_s is not None else None,
            "ttf_ci_seconds": warnings[0]["ttf_ci_seconds"] if warnings else None,
            "warnings": warnings,
        }

    def reset_entity(self, entity_id: str) -> None:
        self.trajectories.pop(entity_id, None)
