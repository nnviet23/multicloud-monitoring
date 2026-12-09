#!/usr/bin/env python3.12
"""
Unified Runtime Engine for MC-CausalGraph-AIOps V4.

Shared identically across:
  - `ai-engine/inference/detector.py` (real-time multi-cloud online inference + Loki + Tempo + Prometheus)
  - `ai-engine/evaluation/benchmark_suite.py` (offline replay, ablations, stress-tests)
  - Unit & integration tests (`tests/chaos/test_v4_engine.py`)

Guarantees zero training/replay/serving skew across all 6 V4 pillars:
  1. MC-STGAT joint cross-cloud graph inference + zero-leakage counterfactual attribution
  2. Hierarchical Split Conformal + EVT-GPD calibration + incident-gated ACI/Page-Hinkley drift monitor
  3. Proactive pre-failure / Time-to-OOM & Time-to-SLO-Breach forecasting
  4. Online Drain log template mining + Grafana Loki integration + silent log-fault detection
  5. Multimodal Graph-Causal Root Cause Localization (Metric + Trace + Log + Onset Precedence)
  6. Incident Fingerprint Memory Retrieval + Grounded Runbook RAG Incident Brief Synthesis
"""

from __future__ import annotations

import json
import os
import time
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
import yaml

from models.causal_rca import MultimodalCausalRCAEngine
from models.conformal_evt import (
    AdaptiveConformalDriftMonitor,
    ConformalEVTCalibrator,
    ConformalMartingaleMonitor,
)
from models.guards import GuardLimits
from models.incident_memory import IncidentMemoryBank
from models.log_intelligence import LogAnomalyAnalyzer, LokiLogClient
from models.predictive_health import ProactiveHealthForecaster
from models.remediation import RunbookRAGAdvisor, synthesize_incident_brief
from models.scoring import DualSlidingWindowScorer, MultiEntityScorer
from models.stgat_predictor import (
    GraphTrafficConservationModel,
    MultiCloudSTGAT,
    build_topology_adjacency,
    compute_stgat_directional_scores,
)


class MultiCloudAIOpsV4Engine:
    """Self-contained orchestrator for all 6 AI Engine V4 capabilities."""

    def __init__(
        self,
        config_path: str,
        models_dir: Optional[str] = None,
        enable_loki: bool = True,
        auto_port_forward_loki: bool = True,
        device: Optional[torch.device] = None,
    ):
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)

        self.config_path = config_path
        self.models_dir = models_dir or self.cfg["training"]["save_dir"]
        self.features: List[str] = list(self.cfg["data"]["features"])
        self.window_size: int = int(self.cfg["data"]["window_size"])
        self.device = device or torch.device("cpu")

        thr_path = os.path.join(self.models_dir, "threshold_config.json")
        ckpt_name = self.cfg["training"].get("checkpoint_name", "stgat_predictor.pt")
        ckpt_path = os.path.join(self.models_dir, ckpt_name)
        mem_path = os.path.join(self.models_dir, "incident_memory.json")

        with open(thr_path, "r", encoding="utf-8") as f:
            self.threshold_meta = json.load(f)

        self.limits = GuardLimits(self.threshold_meta.get("slo_guards"))
        self.scoring_cfg = dict(self.threshold_meta.get("scoring_config", self.cfg["model"].get("scoring", {})))

        # 1. Load trained MC-STGAT model (safe weights_only=True)
        ckpt = torch.load(ckpt_path, map_location=self.device, weights_only=True)
        self.model = MultiCloudSTGAT(
            input_dim=int(ckpt.get("input_dim", len(self.features))),
            hidden_dim=int(ckpt.get("hidden_dim", 64)),
            num_layers=int(ckpt.get("num_layers", 2)),
            num_heads=int(ckpt.get("num_heads", 4)),
            num_gat_layers=int(ckpt.get("num_gat_layers", 2)),
            forecast_horizon=int(ckpt.get("forecast_horizon", 3)),
            dropout=float(self.cfg["model"].get("dropout", 0.12)),
            asinh_scale=float(ckpt.get("asinh_scale", 2.5)),
            exogenous_idx=int(ckpt.get("exogenous_idx", 0)),
        ).to(self.device)
        self.model.load_state_dict(ckpt["model_state_dict"])
        self.model.eval()

        # 2. Load Hierarchical Conformal + EVT Calibrator, Conformal Martingale & Drift Monitor
        self.conformal = ConformalEVTCalibrator.from_dict(self.threshold_meta["conformal_evt"])
        cevt_cfg = self.cfg.get("conformal_evt", {})
        self.drift_monitor = AdaptiveConformalDriftMonitor(
            target_alpha=float(cevt_cfg.get("alpha", self.conformal.alpha)),
            gamma=float(cevt_cfg.get("drift_gamma", 0.02)),
            ph_delta=float(cevt_cfg.get("ph_delta", 0.15)),
            ph_lambda=float(cevt_cfg.get("ph_lambda", 12.0)),
        )
        mg_cfg = self.cfg.get("conformal_martingale", {})
        self.martingale_enabled = bool(mg_cfg.get("enabled", True))
        self.martingale = ConformalMartingaleMonitor.from_dict(self.threshold_meta.get("conformal_martingale"))

        tc_cfg = self.cfg.get("traffic_conservation", {})
        self.traffic_conservation_enabled = bool(tc_cfg.get("enabled", True))
        self.tc_min_consecutive = int(tc_cfg.get("min_consecutive", 2))
        self.traffic_conservation = GraphTrafficConservationModel.from_dict(
            self.threshold_meta.get("traffic_conservation")
        )
        self.tc_consec_breaches: Dict[str, int] = {}
        self._prev_tc_abs_z: Dict[str, float] = {}
        self._prev_tc_obs_q: Dict[str, float] = {}
        self._last_obs_tokens: Dict[str, object] = {}

        # 3. Per-Entity Dual Sliding Window Scorer (threshold derived per-entity from Conformal-EVT!)
        self.dw_cfg = self.threshold_meta.get("dual_sliding_window", {})
        self.global_threshold = float(self.threshold_meta.get("recommended_threshold_p99", self.conformal.threshold()))
        self.entity_scorers = self._build_entity_scorer_manager()

        # 4. Proactive Health Forecaster
        ph_cfg = self.cfg.get("predictive_health", {})
        self.predictive_enabled = bool(ph_cfg.get("enabled", True))
        self.forecaster = ProactiveHealthForecaster(
            history_seconds=float(ph_cfg.get("history_seconds", 240.0)),
            oom_ram_floor_cliff_pct=float(ph_cfg.get("oom_ram_floor_cliff_pct", 88.0)),
            max_horizon_seconds=float(ph_cfg.get("max_horizon_seconds", 600.0)),
        )

        # 5. Log Intelligence (Loki + Drain)
        log_cfg = self.cfg.get("log_intelligence", {})
        self.log_enabled = bool(enable_loki and log_cfg.get("enabled", True))
        self.log_lookback_s = int(log_cfg.get("lookback_seconds", 30))
        self.log_max_lines = int(log_cfg.get("max_lines_per_cycle", 400))
        self.silent_log_threshold = float(log_cfg.get("silent_fault_threshold", 3.5))
        self.log_analyzer = LogAnomalyAnalyzer(sim_threshold=float(log_cfg.get("sim_threshold", 0.50)))
        self.log_consec_breaches: Dict[str, int] = {}
        self.loki_client: Optional[LokiLogClient] = None
        if self.log_enabled:
            loki_url = self.cfg.get("observability_endpoints", {}).get("loki_url", "http://localhost:3100")
            self.loki_client = LokiLogClient(loki_url, auto_port_forward=auto_port_forward_loki)

        # 6. Multimodal Graph-Causal RCA, Incident Memory & Runbook RAG
        self.causal_rca = MultimodalCausalRCAEngine(use_teastore_prior=True)
        if os.path.isfile(mem_path):
            self.memory_bank = IncidentMemoryBank(path=mem_path)
        else:
            self.memory_bank = IncidentMemoryBank.build_default_seed(path=mem_path)
        self.runbook_advisor = RunbookRAGAdvisor()

    def _build_entity_scorer_manager(self, threshold_override: Optional[float] = None) -> MultiEntityScorer:
        dist = self.threshold_meta["error_distribution"]
        dw = self.dw_cfg

        def make(entity_id: Optional[str] = None):
            if threshold_override is not None:
                thr = float(threshold_override)
                mean_v, std_v = dist["mean"], dist["std"]
            else:
                thr = float(self.conformal.threshold(entity_id))
                e_dist = self.conformal._resolve_dist(entity_id)
                mean_v, std_v = e_dist.mean, e_dist.std
            return DualSlidingWindowScorer(
                base_mean=mean_v,
                base_std=std_v,
                threshold=thr,
                short_w=dw.get("short_window", 3),
                long_w=dw.get("long_window", 18),
                min_consecutive=dw.get("min_consecutive_breaches", 2),
                temperature=None,
            )

        return MultiEntityScorer(make)

    def reset_runtime_state(self, threshold_override: Optional[float] = None) -> None:
        """Resets all stateful sliding windows (useful for independent offline replay runs)."""
        self.entity_scorers = self._build_entity_scorer_manager(threshold_override=threshold_override)
        self.forecaster = ProactiveHealthForecaster(
            history_seconds=self.forecaster.history_seconds,
            oom_ram_floor_cliff_pct=self.forecaster.oom_ram_floor_cliff_pct,
            max_horizon_seconds=self.forecaster.max_horizon_seconds,
        )
        self.causal_rca = MultimodalCausalRCAEngine(use_teastore_prior=True)
        self.drift_monitor = AdaptiveConformalDriftMonitor(target_alpha=self.conformal.alpha)
        self.martingale.reset()
        self.tc_consec_breaches.clear()
        self._prev_tc_abs_z.clear()
        self._prev_tc_obs_q.clear()
        self._last_obs_tokens.clear()
        self.log_consec_breaches.clear()

    def score_graph_cycle(
        self,
        entity_buffers: Dict[str, List[np.ndarray]],
        entity_raw: Dict[str, Dict[str, float]],
        entity_calibrated: Dict[str, bool],
        entity_healthy: Dict[str, bool],
        observation_tokens: Optional[Dict[str, object]] = None,
        trace_summary: Optional[Dict] = None,
        external_logs_by_entity: Optional[Dict[str, List[str]]] = None,
        now: Optional[float] = None,
        scoring_overrides: Optional[Dict] = None,
        threshold_override: Optional[float] = None,
    ) -> Dict[str, object]:
        """Executes ONE full V4 multimodal inference cycle across all active multi-cloud entities."""
        now_ts = float(now if now is not None else time.time())
        trace_summary = trace_summary or {}
        entities = sorted(entity_buffers.keys())
        if not entities:
            return {
                "entity_results": {},
                "dw_res": MultiEntityScorer.aggregate({}),
                "log_summary": {"loki_ok": True, "total_lines": 0, "per_entity": {}},
                "predictive_warnings": [],
                "drift_alerts": [],
                "rca_result": None,
                "incident_brief": None,
                "silent_log_alert_entities": [],
                "subtle_martingale_entities": [],
                "traffic_conservation_alert_entities": [],
            }

        # 1. Assemble synchronized (N, W, F) multi-cloud graph tensor + live Tempo topology prior
        win_stack = np.stack([np.asarray(entity_buffers[eid], dtype=np.float32) for eid in entities], axis=0)
        observed_edges: Dict[Tuple[str, str], float] = {}
        for edge_str, w in trace_summary.get("call_edges", {}).items():
            if "->" in edge_str:
                u, v = edge_str.split("->", 1)
                observed_edges[(u.strip(), v.strip())] = float(w)
        adj_np = build_topology_adjacency(entities, observed_edges=observed_edges, use_service_prior=True)
        healthy_np = np.array([bool(entity_healthy.get(eid, True)) for eid in entities], dtype=bool)

        s_cfg = dict(self.scoring_cfg)
        use_martingale = self.martingale_enabled
        use_traffic_cons = self.traffic_conservation_enabled
        if scoring_overrides:
            ov = dict(scoring_overrides)
            if "use_martingale" in ov:
                use_martingale = bool(ov.pop("use_martingale"))
            if "use_traffic_conservation" in ov:
                use_traffic_cons = bool(ov.pop("use_traffic_conservation"))
            s_cfg.update(ov)

        stgat_out = compute_stgat_directional_scores(
            self.model,
            torch.from_numpy(win_stack).to(self.device),
            self.features,
            adj=torch.from_numpy(adj_np).to(self.device),
            response_healthy_mask=torch.from_numpy(healthy_np).to(self.device),
            **s_cfg,
        )

        # 1b. Cloud-Invariant Multi-Peer Call-Graph Traffic Conservation (Amplification & Silent Blackhole)
        tc_map = (
            self.traffic_conservation.score_cycle(entity_raw)
            if (use_traffic_cons and self.traffic_conservation.service_models)
            else {}
        )

        # 2. Fetch or ingest logs (Loki live or offline supplied) & run online Drain Log Intelligence
        loki_ok = True
        loki_errors: List[str] = []
        logs_by_ent: Dict[str, List[str]] = {}
        total_log_lines = 0
        if external_logs_by_entity is not None:
            logs_by_ent = external_logs_by_entity
            total_log_lines = sum(len(v) for v in logs_by_ent.values())
        elif self.loki_client is not None:
            fetched = self.loki_client.fetch_recent_logs(
                lookback_seconds=self.log_lookback_s,
                limit=self.log_max_lines,
            )
            loki_ok = bool(fetched.get("loki_ok", False))
            loki_errors = list(fetched.get("loki_errors", []))
            logs_by_ent = dict(fetched.get("logs_by_entity", {}))
            total_log_lines = int(fetched.get("total_lines", 0))

        # 3. Per-entity Conformal-EVT scoring + Dual-Window + Proactive Forecaster + Log Intelligence
        entity_results: Dict[str, Dict] = {}
        observations: Dict[str, Tuple[float, object]] = {}
        entity_breached: Dict[str, bool] = {}
        log_results: Dict[str, Dict] = {}
        predictive_warnings: List[Dict] = []
        drift_alerts: List[Dict] = []
        silent_log_alert_entities: List[str] = []
        subtle_martingale_entities: List[str] = []
        tc_alert_entities: List[str] = []
        martingale_map: Dict[str, Dict] = {}

        qps_idx = self.features.index("qps") if "qps" in self.features else 0
        ram_idx = self.features.index("ram_floor_2m_pct") if "ram_floor_2m_pct" in self.features else -1

        for idx, eid in enumerate(entities):
            score = float(stgat_out["entity_scores"][idx])
            feat_sc = stgat_out["feat_scores"][idx]
            cf_attr = stgat_out["counterfactual_attr"][idx]
            exp_z = stgat_out["expected_z"][idx]
            exp_sig = stgat_out["expected_sigma"][idx]
            z_curr = win_stack[idx, -1]
            raw = entity_raw.get(eid, {})

            # Conformal + EVT p-value & entity threshold
            conf = self.conformal.score_entity(score, eid)
            if threshold_override is not None:
                conf["threshold"] = float(threshold_override)
                conf["breached"] = bool(score > threshold_override)

            tok = observation_tokens.get(eid) if observation_tokens else None
            is_new_obs = tok is None or tok != self._last_obs_tokens.get(eid)
            self._last_obs_tokens[eid] = tok

            # Sequential Vovk-Fedorova Conformal Test Martingale (catches persistent below-SLO shifts!)
            if use_martingale:
                mg_res = self.martingale.update(eid, score, conf["conformal_p_value"], new_observation=is_new_obs)
            else:
                mg_res = {
                    "log_wealth": 0.0,
                    "threshold": self.martingale.log_threshold,
                    "consec_elevated": 0,
                    "subtle_shift_detected": False,
                }
            martingale_map[eid] = mg_res
            if mg_res["subtle_shift_detected"]:
                subtle_martingale_entities.append(eid)

            # Sustained Multi-Peer Traffic Conservation breach tracking (amplification / silent blackhole)
            tc_res = tc_map.get(
                eid,
                {
                    "coupled": False,
                    "observed_qps": round(float(raw.get("qps", 0.0)), 3),
                    "expected_qps": round(float(raw.get("qps", 0.0)), 3),
                    "signed_z": 0.0,
                    "abs_z": 0.0,
                    "threshold_z": self.traffic_conservation.z_threshold,
                    "direction": "NORMAL",
                    "breached": False,
                    "peer_median_qps": 0.0,
                },
            )
            if tc_res["breached"]:
                if is_new_obs:
                    prev_z = self._prev_tc_abs_z.get(eid, 0.0)
                    prev_q = self._prev_tc_obs_q.get(eid)
                    obs_q = float(tc_res.get("observed_qps", 0.0))
                    tc_dir = str(tc_res.get("direction", "NORMAL"))
                    # Direction-aware physical recovery / wind-down gate (V4.6):
                    # Prometheus rate([1m]) rolls off over 60s after amplification, blackhole,
                    # or a 100-user flash crowd ends. Clear immediately when QPS is actively
                    # reverting toward normal (falling during amplification, rising during
                    # blackhole) OR abs_z drops sharply (>= 0.40/tick) from an active breach!
                    is_amp_recovering = (
                        tc_dir == "AMPLIFICATION"
                        and prev_q is not None
                        and prev_q > 0.0
                        and obs_q <= 0.88 * prev_q
                    )
                    is_bh_recovering = (
                        tc_dir == "BLACKHOLE"
                        and prev_q is not None
                        and obs_q >= max(prev_q * 1.35, prev_q + 0.15)
                    )
                    is_z_collapsing = (
                        self.tc_consec_breaches.get(eid, 0) >= 1
                        and float(tc_res["abs_z"]) <= prev_z - 0.45
                    )
                    if is_amp_recovering or is_bh_recovering or is_z_collapsing:
                        self.tc_consec_breaches[eid] = 0
                    else:
                        self.tc_consec_breaches[eid] = self.tc_consec_breaches.get(eid, 0) + 1
                    self._prev_tc_abs_z[eid] = float(tc_res["abs_z"])
                    self._prev_tc_obs_q[eid] = obs_q
            else:
                self.tc_consec_breaches[eid] = 0
                if is_new_obs:
                    self._prev_tc_abs_z[eid] = float(tc_res["abs_z"])
                    self._prev_tc_obs_q[eid] = float(tc_res.get("observed_qps", 0.0))
            if self.tc_consec_breaches.get(eid, 0) >= self.tc_min_consecutive:
                tc_alert_entities.append(eid)

            # Online Drain Log Analysis (baseline updated ONLY if entity is healthy and score below threshold!)
            ent_msgs = logs_by_ent.get(eid, [])
            safe_to_learn_log = bool(
                entity_healthy.get(eid, True)
                and not conf["breached"]
                and not mg_res["subtle_shift_detected"]
                and not tc_res["breached"]
            )
            l_res = self.log_analyzer.observe_window(eid, ent_msgs, learn_baseline=safe_to_learn_log)
            log_results[eid] = l_res

            if l_res["log_anomaly_score"] >= self.silent_log_threshold and l_res["error_lines"] >= 2:
                self.log_consec_breaches[eid] = self.log_consec_breaches.get(eid, 0) + 1
            else:
                self.log_consec_breaches[eid] = 0
            if self.log_consec_breaches.get(eid, 0) >= 2:
                silent_log_alert_entities.append(eid)

            # Proactive Pre-Failure Forecasting (Time-to-OOM & Latency Creep)
            hor_ram_z = float(stgat_out["horizon_pred_z"][idx, -1, ram_idx]) if ram_idx >= 0 else None
            pred_res = (
                self.forecaster.update(
                    eid,
                    now_ts,
                    raw,
                    latency_slo_s=self.limits.entity(eid, "server_healthy_s"),
                    stgat_horizon_ram_z=hor_ram_z,
                )
                if self.predictive_enabled
                else {"early_warning": False, "early_warning_risk_pct": 0.0, "time_to_breach_seconds": None, "warnings": []}
            )
            if pred_res.get("early_warning"):
                predictive_warnings.extend(pred_res["warnings"])

            # Incident-gated Drift & Workload Shift Monitor
            ent_incident_flag = bool(
                conf["breached"]
                or mg_res["subtle_shift_detected"]
                or self.tc_consec_breaches.get(eid, 0) >= self.tc_min_consecutive
                or self.log_consec_breaches.get(eid, 0) >= 2
            )
            drift_res = self.drift_monitor.update(
                entity_id=eid,
                score=score,
                conformal_p=conf["conformal_p_value"],
                qps_z=float(z_curr[qps_idx]),
                incident_active=ent_incident_flag,
                response_healthy=bool(entity_healthy.get(eid, True)),
            )
            if drift_res["drift_detected"]:
                drift_alerts.append({"entity": eid, **drift_res})

            # Populate entity result dict (100% compatible with V3 keys + V4/V4.5 enrichments!)
            entity_results[eid] = {
                "mse": score,  # V3 compatibility alias (graph-conformal nonconformity score)
                "stgat_score": score,
                "feat_losses": feat_sc,
                "counterfactual_attr": cf_attr,
                "expected_z": exp_z,
                "expected_sigma": exp_sig,
                "z_vec": z_curr,
                "raw": raw,
                "calibrated": bool(entity_calibrated.get(eid, True)),
                "response_healthy": bool(entity_healthy.get(eid, True)),
                "conformal": conf,
                "martingale": mg_res,
                "traffic_conservation": tc_res,
                "log_analysis": l_res,
                "predictive": pred_res,
                "drift": drift_res,
            }
            observations[eid] = (score, tok)
            entity_breached[eid] = ent_incident_flag

        # 4. Per-Entity Sustained Dual-Window Scoring (ensures consecutive breaches from SAME entity)
        per_entity_scores = self.entity_scorers.update(observations)
        for eid, sc in per_entity_scores.items():
            # Blend conformal confidence into reported likelihood while preserving boundary alignment
            is_subtle = eid in subtle_martingale_entities
            is_tc = eid in tc_alert_entities
            is_slog = eid in silent_log_alert_entities
            l_pct = sc["likelihood_pct"]
            if is_tc:
                l_pct = max(l_pct, 88.0)
            elif is_subtle:
                l_pct = max(l_pct, 80.0)
            elif is_slog:
                l_pct = max(l_pct, 82.0)
            entity_results[eid]["likelihood_pct"] = round(float(l_pct), 2)
            entity_results[eid]["sustained"] = bool(sc["is_sustained_anomaly"] or is_subtle or is_tc or is_slog)

        dw_res = MultiEntityScorer.aggregate(per_entity_scores)
        extra_sustained = sorted(set(silent_log_alert_entities) | set(subtle_martingale_entities) | set(tc_alert_entities))
        if extra_sustained:
            dw_res["sustained_entities"] = sorted(set(dw_res["sustained_entities"]) | set(extra_sustained))
            if not dw_res["is_sustained_anomaly"]:
                if tc_alert_entities:
                    lead = max(tc_alert_entities, key=lambda e: entity_results[e]["traffic_conservation"]["abs_z"])
                    boost_l = 0.88
                elif subtle_martingale_entities:
                    lead = max(subtle_martingale_entities, key=lambda e: entity_results[e]["martingale"]["log_wealth"])
                    boost_l = 0.80
                else:
                    lead = max(silent_log_alert_entities, key=lambda e: log_results[e]["log_anomaly_score"])
                    boost_l = 0.82
                dw_res["is_sustained_anomaly"] = True
                dw_res["entity"] = lead
                dw_res["likelihood_pct"] = max(float(dw_res["likelihood_pct"]), boost_l * 100.0)
                dw_res["likelihood"] = max(float(dw_res["likelihood"]), boost_l)

        # 5. Update Causal Onset Tracker
        incident_active = bool(dw_res["is_sustained_anomaly"])
        self.causal_rca.update_onsets(entity_breached, now_ts, incident_active=incident_active)

        # 6. If sustained anomaly (or caller requests full RCA), run Multimodal Graph-Causal RCA + Brief
        rca_result = None
        incident_brief = None
        if incident_active:
            rca_result = self.causal_rca.localize(
                entity_results=entity_results,
                features=self.features,
                trace_summary=trace_summary,
                log_results=log_results,
                now=now_ts,
                probe_ok=True,
                model_alert=True,
                silent_log_entities=silent_log_alert_entities,
                traffic_conservation_map=tc_map,
                martingale_map=martingale_map,
            )
            root_eid = rca_result["root_cause_entity"]
            root_res = entity_results.get(root_eid, {})
            # Build Observed vs Workload-Conditioned Expected explanation for top counterfactual features
            exp_vs_obs = []
            for cm in rca_result.get("counterfactual_metrics", []):
                fname = cm["feature"]
                if fname in self.features and "expected_z" in root_res:
                    fi = self.features.index(fname)
                    exp_vs_obs.append({
                        "feature": fname,
                        "observed_z": round(float(root_res["z_vec"][fi]), 2),
                        "expected_z": round(float(root_res["expected_z"][fi]), 2),
                        "expected_sigma": round(float(root_res["expected_sigma"][fi]), 2),
                        "attribution_pct": cm["attribution_pct"],
                    })

            similar = self.memory_bank.retrieve_similar(rca_result.get("fault_embedding", []), top_k=2)
            remediation = self.runbook_advisor.advise(
                fault_type=rca_result["fault_type"],
                root_entity=root_eid,
                causes=rca_result.get("causes", []),
                distilled_logs=rca_result.get("distilled_logs", []),
            )
            incident_brief = synthesize_incident_brief(
                rca_result=rca_result,
                conformal_info=root_res.get("conformal", {}),
                predictive_warnings=predictive_warnings,
                similar_incidents=similar,
                remediation=remediation,
                trace_summary=trace_summary,
                expected_vs_observed=exp_vs_obs,
            )
            # Attach causal scores back to entity_results for Prometheus export
            for r_ent in rca_result.get("ranked_entities", []):
                if r_ent["entity"] in entity_results:
                    entity_results[r_ent["entity"]]["causal_score"] = r_ent["causal_score"]

        return {
            "entity_results": entity_results,
            "dw_res": dw_res,
            "log_summary": {
                "loki_ok": loki_ok,
                "loki_errors": loki_errors,
                "total_lines": total_log_lines,
                "per_entity": log_results,
            },
            "predictive_warnings": predictive_warnings,
            "drift_alerts": drift_alerts,
            "rca_result": rca_result,
            "incident_brief": incident_brief,
            "silent_log_alert_entities": silent_log_alert_entities,
            "subtle_martingale_entities": subtle_martingale_entities,
            "traffic_conservation_alert_entities": tc_alert_entities,
            "attention_matrix": stgat_out["attention"].tolist(),
            "entities_order": entities,
        }

    def close(self) -> None:
        if self.loki_client is not None:
            self.loki_client.close()
