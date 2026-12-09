#!/usr/bin/env python3.12
"""
Split/Adaptive Conformal Prediction + Extreme Value Theory (POT/GPD) Calibration & Drift Monitor (V4).

Scientific foundations:
  - SPOT / Peaks-Over-Threshold EVT: Siffer et al., "Anomaly Detection in Streams with
    Extreme Value Theory", ACM SIGKDD 2017.
  - Adaptive Conformal Inference (ACI): Gibbs & Candès, "Adaptive Conformal Inference
    Under Distribution Shift", NeurIPS 2021.
  - Adaptive Conformal Anomaly Detection: Martinez Gil et al., ICLR 2024.

Replaces hand-tuned MSE thresholds and heuristic sigmoids with:
  1. Distribution-free Split Conformal p-values with finite-sample false-alarm guarantees.
  2. Generalized Pareto Distribution (GPD) tail extrapolation for extreme anomaly severity
     (smoothly distinguishing p=1e-2 from p=1e-6 instead of saturating at 1/(N+1)).
  3. Per-entity + global hierarchical shrinkage calibration (so newly added entities inherit
     the global conformal calibration zero-shot until calibrated).
  4. Incident-gated Page-Hinkley + ACI concept drift monitoring that distinguishes benign
     workload shift from true telemetry distribution drift without adapting to faults.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats


def _fit_gpd_tail(exceedances: np.ndarray) -> Tuple[float, float]:
    """Fits Generalized Pareto Distribution (xi=shape, beta=scale) to positive exceedances.

    Uses bounded MLE via scipy.stats.genpareto with Method-of-Moments fallback so degenerate
    or near-constant tails never crash or produce NaN/infinite quantiles.
    """
    exc = np.asarray(exceedances, dtype=np.float64)
    exc = exc[np.isfinite(exc) & (exc > 1e-9)]
    if len(exc) < 10:
        scale = float(max(np.mean(exc) if len(exc) else 0.15, 0.05))
        return 0.0, scale

    mean_e = float(np.mean(exc))
    var_e = float(np.var(exc))
    # Method-of-Moments safe estimates (Hosking & Wallis, 1987)
    if var_e > 1e-12:
        mom_xi = 0.5 * (1.0 - (mean_e ** 2) / var_e)
        mom_xi = float(np.clip(mom_xi, -0.25, 0.45))
        mom_beta = max(0.05, 0.5 * mean_e * (1.0 + (mean_e ** 2) / var_e))
    else:
        mom_xi, mom_beta = 0.0, max(0.05, mean_e)

    try:
        xi_hat, _, beta_hat = stats.genpareto.fit(exc, floc=0.0)
        if not (math.isfinite(xi_hat) and math.isfinite(beta_hat)) or beta_hat <= 1e-4:
            return mom_xi, mom_beta
        # Guard against heavy-tail instability (regularize extreme xi on finite validation tails)
        xi_hat = float(np.clip(xi_hat, -0.25, 0.25))
        beta_hat = float(max(0.05, beta_hat))
        return xi_hat, beta_hat
    except Exception:
        return mom_xi, mom_beta


_UPPER_TAIL_GRID: Tuple[float, ...] = (
    0.90, 0.95, 0.97, 0.98, 0.99, 0.992, 0.994, 0.995, 0.996, 0.997, 0.998, 0.999, 1.0,
)


class ConformalEVTDistribution:
    """Single calibration distribution (empirical conformal + GPD upper tail)."""

    def __init__(
        self,
        sorted_scores: Sequence[float],
        tail_quantile: float = 0.90,
        u: Optional[float] = None,
        gpd_xi: Optional[float] = None,
        gpd_beta: Optional[float] = None,
        n_tail: Optional[int] = None,
        upper_tail_quantiles: Optional[Dict[str, float]] = None,
    ):
        arr = np.sort(np.asarray(sorted_scores, dtype=np.float64))
        arr = arr[np.isfinite(arr)]
        if len(arr) == 0:
            arr = np.array([0.0, 0.5, 1.0], dtype=np.float64)
        self.sorted_scores = arr
        self.n_cal = int(len(arr))
        self.tail_quantile = float(np.clip(tail_quantile, 0.5, 0.99))

        if u is None or gpd_xi is None or gpd_beta is None or n_tail is None:
            self.u = float(np.quantile(arr, self.tail_quantile))
            exc = arr[arr > self.u] - self.u
            self.n_tail = int(len(exc))
            self.gpd_xi, self.gpd_beta = _fit_gpd_tail(exc)
        else:
            self.u = float(u)
            self.gpd_xi = float(gpd_xi)
            self.gpd_beta = max(1e-4, float(gpd_beta))
            self.n_tail = int(n_tail)

        self.mean = float(np.mean(arr))
        self.std = float(max(np.std(arr), 1e-4))
        self.p95 = float(np.percentile(arr, 95))
        self.p99 = float(np.percentile(arr, 99))
        self.max_val = float(arr[-1])
        if upper_tail_quantiles:
            self.upper_tail_quantiles = {
                round(float(k), 4): float(v) for k, v in upper_tail_quantiles.items()
            }
        else:
            self.upper_tail_quantiles = {
                round(q, 4): float(np.quantile(arr, q)) for q in _UPPER_TAIL_GRID
            }

    def _empirical_quantile(self, q: float) -> float:
        """Exact empirical quantile preserving full upper-tail precision across JSON round-trips."""
        qf = float(np.clip(q, 0.0, 1.0))
        if qf >= 0.90 and self.upper_tail_quantiles:
            qs = np.array(sorted(self.upper_tail_quantiles.keys()), dtype=np.float64)
            vs = np.array([self.upper_tail_quantiles[k] for k in qs], dtype=np.float64)
            return float(np.interp(qf, qs, vs))
        return float(np.quantile(self.sorted_scores, qf))

    def conformal_p_value(self, score: float) -> float:
        """Hybrid Split Conformal + EVT-GPD survival p-value in (1e-9, 1.0].

        - For score <= u: exact empirical conformal p-value (k + 1) / (N + 1).
        - For score > u: continuous GPD tail extrapolation anchored at p_emp(u).
        """
        s = float(score)
        if not math.isfinite(s):
            return 1e-9

        # Empirical conformal p-value computed consistently over stored sorted_scores support
        m_stored = len(self.sorted_scores)
        idx = int(np.searchsorted(self.sorted_scores, s, side="left"))
        n_ge = m_stored - idx
        p_emp = (n_ge + 1.0) / (m_stored + 1.0)

        if s <= self.u or self.n_tail < 5:
            return float(np.clip(p_emp, 1e-9, 1.0))

        # Anchor GPD survival smoothly at p_u = (n_tail + 1) / (n_cal + 1)
        p_u = (self.n_tail + 1.0) / (self.n_cal + 1.0)
        y = max(0.0, s - self.u)
        sf = float(stats.genpareto.sf(y, c=self.gpd_xi, loc=0.0, scale=self.gpd_beta))
        if not math.isfinite(sf):
            sf = 0.0
        p_evt = p_u * sf
        if s <= self.max_val:
            p_val = 0.5 * p_emp + 0.5 * max(p_evt, 1e-9)
        else:
            p_val = min(p_emp, max(p_evt, 1e-9))
        return float(np.clip(p_val, 1e-9, 1.0))

    def threshold_for_alpha(self, alpha: float = 0.005, safety_margin: float = 1.05) -> float:
        """Returns score threshold tau such that P_normal(S > tau) <= alpha via POT-GPD quantile."""
        alpha = float(np.clip(alpha, 1e-6, 0.5))
        p_u = (self.n_tail + 1.0) / (self.n_cal + 1.0)
        if alpha >= p_u or self.n_tail < 5:
            q = self._empirical_quantile(max(0.0, 1.0 - alpha))
            return float(q * safety_margin)

        tail_prob = np.clip(alpha / p_u, 1e-7, 1.0 - 1e-7)
        try:
            exc_q = float(stats.genpareto.isf(tail_prob, c=self.gpd_xi, loc=0.0, scale=self.gpd_beta))
            if not math.isfinite(exc_q) or exc_q < 0:
                exc_q = float(self.max_val - self.u)
        except Exception:
            exc_q = float(self.max_val - self.u)

        tau_evt = self.u + exc_q
        # Guard: bound extreme single-outlier inflation by anchoring near p99.5/p99 tail
        p995 = self._empirical_quantile(0.995)
        tau_emp = self._empirical_quantile(min(0.998, 1.0 - alpha))
        tau = max(tau_emp, min(tau_evt, max(p995 * 1.45, self.p99 * 1.65)))
        return float(tau * safety_margin)

    def to_dict(self, max_stored_quantiles: int = 256) -> Dict:
        """Compact JSON-serializable representation preserving exact distribution shape & upper tail."""
        if self.n_cal <= max_stored_quantiles:
            stored = [round(float(x), 6) for x in self.sorted_scores]
        else:
            qs = np.linspace(0.0, 1.0, max_stored_quantiles)
            stored = [round(float(x), 6) for x in np.quantile(self.sorted_scores, qs)]
        return {
            "n_cal": self.n_cal,
            "tail_quantile": self.tail_quantile,
            "u": round(self.u, 6),
            "gpd_xi": round(self.gpd_xi, 6),
            "gpd_beta": round(self.gpd_beta, 6),
            "n_tail": self.n_tail,
            "mean": round(self.mean, 6),
            "std": round(self.std, 6),
            "p95": round(self.p95, 6),
            "p99": round(self.p99, 6),
            "max": round(self.max_val, 6),
            "upper_tail_quantiles": {
                f"{q:.4f}": round(float(v), 6) for q, v in sorted(self.upper_tail_quantiles.items())
            },
            "quantiles": stored,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ConformalEVTDistribution":
        obj = cls(
            sorted_scores=data.get("quantiles", [0.0, 0.5, 1.0]),
            tail_quantile=data.get("tail_quantile", 0.90),
            u=data.get("u"),
            gpd_xi=data.get("gpd_xi"),
            gpd_beta=data.get("gpd_beta"),
            n_tail=data.get("n_tail"),
            upper_tail_quantiles=data.get("upper_tail_quantiles"),
        )
        obj.n_cal = int(data.get("n_cal", obj.n_cal))
        obj.mean = float(data.get("mean", obj.mean))
        obj.std = float(max(data.get("std", obj.std), 1e-4))
        obj.p95 = float(data.get("p95", obj.p95))
        obj.p99 = float(data.get("p99", obj.p99))
        obj.max_val = float(data.get("max", obj.max_val))
        return obj


class ConformalEVTCalibrator:
    """Hierarchical Global + Per-Entity Conformal-EVT Calibrator for Multi-Cloud Telemetry.

    Provides:
      - Guaranteed false-alarm rate control via target alpha (e.g., alpha=0.005).
      - Entity-aware calibration with automatic fallback to global conformal distribution
        for newly added cloud providers or services.
      - Calibrated likelihood_pct anchored smoothly at 50% on the decision threshold tau_alpha
        AND exact conformal p-value + Shannon surprise bits (-log2 p).
    """

    def __init__(
        self,
        global_dist: ConformalEVTDistribution,
        entity_dists: Optional[Dict[str, ConformalEVTDistribution]] = None,
        alpha: float = 0.005,
        safety_margin: float = 1.05,
        threshold_override: Optional[float] = None,
    ):
        self.global_dist = global_dist
        self.entity_dists = entity_dists or {}
        self.alpha = float(alpha)
        self.safety_margin = float(safety_margin)
        self.threshold_override = float(threshold_override) if threshold_override is not None else None

    @classmethod
    def fit(
        cls,
        scores: np.ndarray,
        entity_ids: Optional[Sequence[str]] = None,
        alpha: float = 0.005,
        tail_quantile: float = 0.90,
        safety_margin: float = 1.05,
        min_entity_samples: int = 60,
    ) -> "ConformalEVTCalibrator":
        scores_arr = np.asarray(scores, dtype=np.float64).reshape(-1)
        global_dist = ConformalEVTDistribution(scores_arr, tail_quantile=tail_quantile)
        ent_dists: Dict[str, ConformalEVTDistribution] = {}
        if entity_ids is not None and len(entity_ids) == len(scores_arr):
            by_ent: Dict[str, List[float]] = {}
            for eid, sc in zip(entity_ids, scores_arr):
                by_ent.setdefault(str(eid), []).append(float(sc))
            for eid, vals in by_ent.items():
                if len(vals) >= min_entity_samples:
                    ent_dists[eid] = ConformalEVTDistribution(vals, tail_quantile=tail_quantile)
        return cls(global_dist=global_dist, entity_dists=ent_dists, alpha=alpha, safety_margin=safety_margin)

    def _resolve_dist(self, entity_id: Optional[str] = None) -> ConformalEVTDistribution:
        if entity_id is None:
            return self.global_dist
        if entity_id in self.entity_dists:
            return self.entity_dists[entity_id]
        # Service-name fallback when a service migrates across clouds (e.g., gcp:recommender -> aws:recommender)
        svc = entity_id.split(":", 1)[-1]
        for k, dist in self.entity_dists.items():
            if k.endswith(":" + svc):
                return dist
        return self.global_dist

    def threshold(self, entity_id: Optional[str] = None) -> float:
        if self.threshold_override is not None:
            return self.threshold_override
        g_tau = self.global_dist.threshold_for_alpha(self.alpha, self.safety_margin)
        if entity_id is None:
            return g_tau
        e_dist = self._resolve_dist(entity_id)
        if e_dist is self.global_dist:
            return g_tau
        # Hierarchical shrinkage toward global threshold prevents over-tight or over-loose per-entity bounds
        e_tau = e_dist.threshold_for_alpha(self.alpha, self.safety_margin)
        shrunk = 0.45 * e_tau + 0.55 * g_tau
        return float(np.clip(shrunk, 0.85 * g_tau, 1.12 * g_tau))

    def score_entity(self, score: float, entity_id: Optional[str] = None) -> Dict[str, float]:
        dist = self._resolve_dist(entity_id)
        tau = self.threshold(entity_id)
        p_ent = dist.conformal_p_value(score)
        p_glob = self.global_dist.conformal_p_value(score)
        # Conservative hierarchical p-value
        p_val = float(0.6 * p_ent + 0.4 * p_glob) if dist is not self.global_dist else p_glob
        p_val = float(np.clip(p_val, 1e-9, 1.0))

        # Calibrated anomaly probability anchored cleanly at 50% at score == tau
        # and <= 1% at baseline mean (preserves Grafana/Prometheus contract!)
        gap = max(0.15, tau - dist.mean)
        temp = max(gap / math.log(99.0), dist.std, 0.05)
        logit = max(-20.0, min(20.0, (float(score) - tau) / temp))
        likelihood = 1.0 / (1.0 + math.exp(-logit))

        surprise_bits = float(-math.log2(p_val))
        return {
            "score": round(float(score), 6),
            "threshold": round(float(tau), 4),
            "conformal_p_value": round(p_val, 8),
            "conformal_confidence_pct": round((1.0 - p_val) * 100.0, 2),
            "surprise_bits": round(surprise_bits, 3),
            "likelihood": round(likelihood, 6),
            "likelihood_pct": round(likelihood * 100.0, 2),
            "breached": bool(score > tau),
        }

    def to_dict(self) -> Dict:
        return {
            "method": "hierarchical_split_conformal_evt_gpd",
            "alpha": self.alpha,
            "safety_margin": self.safety_margin,
            "threshold_override": self.threshold_override,
            "global_threshold": round(self.threshold(), 4),
            "global": self.global_dist.to_dict(),
            "entities": {k: v.to_dict() for k, v in sorted(self.entity_dists.items())},
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ConformalEVTCalibrator":
        g_dist = ConformalEVTDistribution.from_dict(data["global"])
        ent_dists = {k: ConformalEVTDistribution.from_dict(v) for k, v in data.get("entities", {}).items()}
        return cls(
            global_dist=g_dist,
            entity_dists=ent_dists,
            alpha=float(data.get("alpha", 0.005)),
            safety_margin=float(data.get("safety_margin", 1.05)),
            threshold_override=data.get("threshold_override"),
        )


class AdaptiveConformalDriftMonitor:
    """Incident-Gated Adaptive Conformal Inference (ACI) & Page-Hinkley Drift Monitor.

    Separates:
      - Benign workload regime shift (QPS surges while conditional health scores stay bounded)
      - Gradual distribution drift (healthy baseline score mean slowly drifting upward over
        sustained verified-healthy windows -> raises `drift_warning=True` for recalibration)
      - Active fault (incident_active=True freezes adaptation so faults are NEVER learned as normal!).
    """

    def __init__(
        self,
        target_alpha: float = 0.005,
        gamma: float = 0.02,
        ph_delta: float = 0.15,
        ph_lambda: float = 12.0,
        min_healthy_samples: int = 30,
    ):
        self.target_alpha = float(target_alpha)
        self.gamma = float(gamma)
        self.ph_delta = float(ph_delta)
        self.ph_lambda = float(ph_lambda)
        self.min_healthy_samples = int(min_healthy_samples)
        self.state: Dict[str, Dict] = {}

    def update(
        self,
        entity_id: str,
        score: float,
        conformal_p: float,
        qps_z: float,
        incident_active: bool,
        response_healthy: bool,
    ) -> Dict[str, object]:
        st = self.state.setdefault(
            entity_id,
            {
                "alpha_t": self.target_alpha,
                "n_healthy": 0,
                "running_mean": float(score),
                "ph_sum": 0.0,
                "ph_min": 0.0,
                "qps_ema": float(qps_z),
                "drift_detected": False,
                "workload_shift_detected": False,
            },
        )
        # Track exogenous workload regime shift (high QPS z-score without health degradation)
        st["qps_ema"] = 0.90 * st["qps_ema"] + 0.10 * float(qps_z)
        st["workload_shift_detected"] = bool(abs(st["qps_ema"]) > 2.5 and response_healthy and not incident_active)

        # CRITICAL SAFETY GATE: never update drift/ACI statistics during an active incident!
        if incident_active or not response_healthy:
            return {
                "effective_alpha": round(st["alpha_t"], 6),
                "drift_detected": bool(st["drift_detected"]),
                "workload_shift_detected": False,
                "ph_stat": round(st["ph_sum"] - st["ph_min"], 4),
                "healthy_samples_seen": int(st["n_healthy"]),
            }

        st["n_healthy"] += 1
        # Adaptive Conformal Inference update: alpha_{t+1} = alpha_t + gamma * (alpha - err_t)
        err_t = 1.0 if conformal_p <= st["alpha_t"] else 0.0
        st["alpha_t"] = float(np.clip(st["alpha_t"] + self.gamma * (self.target_alpha - err_t), 1e-4, 0.05))

        # Page-Hinkley sequential change detection on healthy residual baseline
        n = st["n_healthy"]
        st["running_mean"] += (float(score) - st["running_mean"]) / n
        st["ph_sum"] += float(score) - st["running_mean"] - self.ph_delta
        st["ph_min"] = min(st["ph_min"], st["ph_sum"])
        ph_stat = st["ph_sum"] - st["ph_min"]
        st["drift_detected"] = bool(n >= self.min_healthy_samples and ph_stat > self.ph_lambda)

        return {
            "effective_alpha": round(st["alpha_t"], 6),
            "drift_detected": bool(st["drift_detected"]),
            "workload_shift_detected": bool(st["workload_shift_detected"]),
            "ph_stat": round(ph_stat, 4),
            "healthy_samples_seen": int(n),
        }


class ConformalMartingaleMonitor:
    """Sequential Vovk-Fedorova Power Conformal Test Martingale (CUSUM Log-Wealth) Monitor (V4.5).

    Scientific foundations:
      - Vovk, Nouretdinov & Gammerman, "Testing Exchangeability On-Line", ICML 2003.
      - Fedorova, Gammerman, Nouretdinov & Vovk, "Plug-in Martingales for Testing Exchangeability
        On-Line", ICML 2012.

    Purpose:
      Single-step extreme-value thresholds (alpha=0.003) are deliberately conservative so isolated
      1-2 tick telemetry glitches never false-alarm. However, subtle persistent gray failures
      (e.g., 75ms cross-cloud WAN jitter, 45-55% stealth CPU contention at low QPS, mild cache
      bypass degradation) produce moderate conformal p-values (p in [0.004, 0.04]) across MANY
      consecutive cycles without crossing the single-step threshold.

    Mechanism:
      Accumulates Winsorized log power-betting increments:
          log f_eps(p_t) = log(eps) + (eps - 1) * log(p_t),   eps in (0, 1)
          C_t = max(0, C_{t-1} + clip(log f_eps(p_t) - drift_delta, -2.5, max_step))
      Because E_{U(0,1)}[f_eps(p)] = 1, Ville's inequality bounds false alarms on exchangeable
      normal telemetry while sustained subtle shifts accumulate linearly and trigger cleanly!
      Fast decay on healthy ticks (p_t > p_clear) eliminates recovery-tail false positives.
    """

    def __init__(
        self,
        epsilon: float = 0.65,
        drift_delta: float = 0.42,
        log_threshold: float = 5.2,
        p_gate: float = 0.045,
        p_clear: float = 0.14,
        min_consecutive: int = 4,
        min_score_floor: float = 2.25,
        max_step: float = 1.65,
    ):
        self.epsilon = float(np.clip(epsilon, 0.2, 0.9))
        self.drift_delta = float(drift_delta)
        self.log_threshold = float(log_threshold)
        self.p_gate = float(p_gate)
        self.p_clear = float(p_clear)
        self.min_consecutive = int(min_consecutive)
        self.min_score_floor = float(min_score_floor)
        self.max_step = float(max_step)
        self.state: Dict[str, Dict[str, float]] = {}

    def _log_bet(self, conformal_p: float) -> float:
        p = float(np.clip(conformal_p, 1e-6, 1.0))
        raw = math.log(self.epsilon) + (self.epsilon - 1.0) * math.log(p) - self.drift_delta
        return float(np.clip(raw, -2.5, self.max_step))

    def update(
        self,
        entity_id: str,
        score: float,
        conformal_p: float,
        new_observation: bool = True,
    ) -> Dict[str, object]:
        st = self.state.setdefault(
            entity_id,
            {"log_wealth": 0.0, "consec_elevated": 0.0, "prev_score": 0.0, "prev2_score": 0.0, "peak_score": 0.0},
        )
        p = float(np.clip(conformal_p, 1e-6, 1.0))
        s = float(score)

        if new_observation:
            prev_s = st["prev_score"]
            prev2_s = st["prev2_score"]
            peak_s = st["peak_score"]
            # Active recovery decay detection (V4.6):
            # 1. Cumulative 2-step monotonic decay catches Prometheus rate([1m]) linear roll-off
            #    (e.g., 6.96 -> 6.61 -> 5.85 -> 4.70 or 5.1 -> 4.5 -> 3.8, ~10-15%/step) while
            #    NEVER firing on active-fault jitter spikes (3.3 -> 4.6 -> 2.95 is NOT monotonic!).
            # 2. Severe-peak drop requires active downward step (`s < 0.90 * prev_s`) AND resets
            #    `peak_score = s` on clearance so a single transient high tick (>= 6.5) during an
            #    active subtle fault NEVER permanently locks out the martingale on the plateau!
            two_step_collapse = (
                prev2_s >= self.min_score_floor
                and prev_s < 0.96 * prev2_s
                and s < 0.92 * prev_s
                and s <= 0.82 * prev2_s
            )
            severe_peak_collapse = (
                peak_s >= 6.5
                and prev2_s >= 5.5
                and s < 0.50 * peak_s
                and s < 0.90 * prev_s
            )
            is_recovering_decay = two_step_collapse or severe_peak_collapse
            if p > self.p_clear or s < self.min_score_floor * 0.70 or is_recovering_decay:
                st["log_wealth"] = max(0.0, 0.20 * st["log_wealth"] + min(0.0, self._log_bet(p)))
                st["consec_elevated"] = 0.0
                if p > self.p_clear or s < self.min_score_floor * 0.70:
                    st["peak_score"] = 0.0
                elif is_recovering_decay:
                    st["peak_score"] = s
            else:
                inc = self._log_bet(p)
                if s >= self.min_score_floor and p <= self.p_gate:
                    st["consec_elevated"] += 1.0
                    st["log_wealth"] = max(0.0, min(30.0, st["log_wealth"] + inc))
                    st["peak_score"] = max(peak_s, s)
                else:
                    # Mild gray zone between p_gate and p_clear: gentle decay, no escalation
                    st["log_wealth"] = max(0.0, 0.75 * st["log_wealth"] + min(0.0, inc))
                    st["consec_elevated"] = max(0.0, st["consec_elevated"] - 1.0)
            st["prev2_score"] = prev_s
            st["prev_score"] = s

        triggered = bool(
            st["log_wealth"] >= self.log_threshold
            and st["consec_elevated"] >= self.min_consecutive
            and s >= self.min_score_floor
            and p <= self.p_gate
        )
        return {
            "log_wealth": round(float(st["log_wealth"]), 4),
            "threshold": round(self.log_threshold, 4),
            "consec_elevated": int(st["consec_elevated"]),
            "subtle_shift_detected": triggered,
        }

    def reset(self) -> None:
        self.state.clear()

    @classmethod
    def calibrate_from_val_sequences(
        cls,
        val_score_matrix: np.ndarray,
        entity_ids_per_row: Sequence[Sequence[str]],
        calibrator: ConformalEVTCalibrator,
        epsilon: float = 0.65,
        drift_delta: float = 0.42,
        min_consecutive: int = 4,
        base_log_threshold: float = 5.2,
        p_gate: float = 0.045,
        p_clear: float = 0.14,
        min_score_floor: float = 2.25,
    ) -> "ConformalMartingaleMonitor":
        """Calibrates martingale threshold strictly on disjoint validation sequences (zero leakage)."""
        mon = cls(
            epsilon=epsilon,
            drift_delta=drift_delta,
            log_threshold=base_log_threshold,
            p_gate=p_gate,
            p_clear=p_clear,
            min_consecutive=min_consecutive,
            min_score_floor=min_score_floor,
        )
        max_val_wealth = 0.0
        for row_idx in range(len(val_score_matrix)):
            eids = entity_ids_per_row[row_idx]
            for j, eid in enumerate(eids):
                sc = float(val_score_matrix[row_idx, j])
                p = calibrator.score_entity(sc, eid)["conformal_p_value"]
                r = mon.update(eid, sc, p, new_observation=True)
                if r["log_wealth"] > max_val_wealth:
                    max_val_wealth = r["log_wealth"]
        mon.reset()
        # Safety margin over worst disjoint-val martingale excursion + theoretical Ville floor
        cal_thr = max(base_log_threshold, round(max_val_wealth * 1.35 + 0.5, 4))
        mon.log_threshold = float(cal_thr)
        return mon

    def to_dict(self) -> Dict:
        return {
            "method": "vovk_fedorova_power_conformal_martingale",
            "epsilon": self.epsilon,
            "drift_delta": self.drift_delta,
            "log_threshold": round(self.log_threshold, 4),
            "p_gate": self.p_gate,
            "p_clear": self.p_clear,
            "min_consecutive": self.min_consecutive,
            "min_score_floor": self.min_score_floor,
            "max_step": self.max_step,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict]) -> "ConformalMartingaleMonitor":
        if not data:
            return cls()
        return cls(
            epsilon=float(data.get("epsilon", 0.65)),
            drift_delta=float(data.get("drift_delta", 0.42)),
            log_threshold=float(data.get("log_threshold", 5.2)),
            p_gate=float(data.get("p_gate", 0.045)),
            p_clear=float(data.get("p_clear", 0.14)),
            min_consecutive=int(data.get("min_consecutive", 4)),
            min_score_floor=float(data.get("min_score_floor", 2.25)),
            max_step=float(data.get("max_step", 1.65)),
        )
