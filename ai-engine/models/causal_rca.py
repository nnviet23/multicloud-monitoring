#!/usr/bin/env python3.12
"""
MC-CausalRCA: Multimodal Graph-Causal Root Cause Localization & Fault Classification Engine (V4).

Scientific foundations:
  - BARO: Pham et al., "BARO: Robust Root Cause Analysis for Microservices via Multivariate
    Bayesian Online Change Point Detection", ESEC/FSE 2024 (Best Artifact Award).
  - MicroRank: Yu et al., "MicroRank: End-to-End Latency Issue Localization with Extended
    Spectrum Analysis in Microservice Environments", WWW 2021.
  - Nezha: Yu et al., ESEC/FSE 2023 (Multimodal metric + trace + log event fusion).
  - DiagFusion: Zhang et al., IEEE TSE 2023 (Topology graph message passing for RCA & fault type).

Replaces hardcoded `if/else` RCA signatures with a general, topology-agnostic probabilistic
graph-causal localization engine working identically on:
  - Our live Multi-Cloud TeaStore 3/4-cluster lab (Prometheus + Tempo + Loki), AND
  - External peer-reviewed public benchmarks (RCAEval RE2/RE3: Online Boutique, Sock Shop, Train Ticket).

Core Pipeline:
  1. Robust Fault-Onset & Change-Point Scoring (BARO-style median/IQR nonparametric shift +
     exact onset timestamp ordering -> causes precede downstream/upstream symptoms).
  2. Dynamic Service Dependency Graph (built from OpenTelemetry/Tempo traces or learned
     lagged cross-correlation when traces are absent).
  3. Causal Random Walk / Personalized PageRank over the call graph (edges oriented
     caller -> callee so blame propagates downstream to the deepest anomalous bottleneck,
     discounting victim entrypoints whose self-time is small compared to downstream wait).
  4. Zero-Leakage Multimodal Evidence Fusion:
       Metric Counterfactual Residual + Trace Span Decomposition + Drain Log Anomaly Lift
       + Temporal Precedence + Cross-Cloud WAN Link Localization.
  5. Prototype-Embedding Fault-Type Classification + Novelty Detection (`UNKNOWN_NOVEL_FAULT`).
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import networkx as nx
import numpy as np

from models.stgat_predictor import DEFAULT_SERVICE_PRIOR_EDGES


# Canonical multimodal fault prototypes over structured signature features:
# [srv_lat, cli_lat, err_5xx, cpu, ram_max, ram_floor, gc, trace_wan, trace_db, trace_self,
#  log_oom_gc, log_db, log_net, log_5xx_exc, qps_cons_surge, qps_cons_drop]
_PROTOTYPE_KEYS = (
    "server_latency_p95",
    "client_latency_p95",
    "error_rate_5xx",
    "max_pod_cpu_pct",
    "max_pod_ram_pct",
    "ram_floor_2m_pct",
    "gc_pause_rate",
    "trace_wan_share",
    "trace_db_share",
    "trace_self_share",
    "log_oom_gc",
    "log_db",
    "log_net",
    "log_5xx_exc",
    "qps_cons_surge",
    "qps_cons_drop",
)

FAULT_PROTOTYPES: Dict[str, np.ndarray] = {
    "CROSS_CLOUD_WAN_DELAY": np.array(
        [0.45, 0.70, 0.00, 0.00, 0.00, 0.00, 0.00, 1.00, 0.00, 0.05, 0.00, 0.00, 0.65, 0.00, 0.00, 0.00], dtype=np.float64
    ),
    "DATABASE_BOTTLENECK": np.array(
        [0.65, 0.15, 0.05, 0.05, 0.00, 0.00, 0.00, 0.00, 1.00, 0.15, 0.00, 0.90, 0.05, 0.05, 0.00, 0.00], dtype=np.float64
    ),
    "MEMORY_LEAK_GC_STALL": np.array(
        [0.35, 0.05, 0.05, 0.15, 0.75, 0.95, 0.90, 0.00, 0.00, 0.25, 1.00, 0.00, 0.00, 0.05, 0.00, 0.00], dtype=np.float64
    ),
    "SERVICE_CPU_BOTTLENECK": np.array(
        [0.55, 0.05, 0.10, 1.00, 0.05, 0.00, 0.05, 0.00, 0.00, 0.85, 0.00, 0.00, 0.00, 0.05, 0.00, 0.00], dtype=np.float64
    ),
    "HTTP_5XX_APPLICATION_ERROR": np.array(
        [0.20, 0.05, 1.00, 0.05, 0.00, 0.00, 0.00, 0.00, 0.00, 0.20, 0.00, 0.00, 0.10, 0.95, 0.00, 0.00], dtype=np.float64
    ),
    "SILENT_LOG_EXCEPTION_STORM": np.array(
        [0.05, 0.00, 0.25, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.05, 0.30, 0.30, 0.25, 1.00, 0.00, 0.00], dtype=np.float64
    ),
    "SUBTLE_CORRELATION_DEGRADATION": np.array(
        [0.75, 0.50, 0.00, 0.45, 0.15, 0.05, 0.05, 0.10, 0.10, 0.45, 0.00, 0.00, 0.15, 0.00, 0.10, 0.10], dtype=np.float64
    ),
    "TRAFFIC_AMPLIFICATION_STORM": np.array(
        [0.20, 0.05, 0.00, 0.25, 0.10, 0.05, 0.05, 0.00, 0.10, 0.15, 0.00, 0.00, 0.00, 0.00, 1.00, 0.00], dtype=np.float64
    ),
    "SILENT_TRAFFIC_BLACKHOLE": np.array(
        [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.10, 0.00, 0.00, 1.00], dtype=np.float64
    ),
}


def robust_change_point_score(normal_series: np.ndarray, fault_series: np.ndarray) -> float:
    """BARO-inspired nonparametric robust shift statistic (median/IQR-normalized max shift).

    Handles heavy-tailed microservice KPIs cleanly without parametric Gaussian assumptions.
    """
    n_vals = np.asarray(normal_series, dtype=np.float64)
    f_vals = np.asarray(fault_series, dtype=np.float64)
    n_vals = n_vals[np.isfinite(n_vals)]
    f_vals = f_vals[np.isfinite(f_vals)]
    if len(n_vals) < 3 or len(f_vals) < 1:
        return 0.0
    med = float(np.median(n_vals))
    iqr = float(np.percentile(n_vals, 75) - np.percentile(n_vals, 25))
    mad = float(np.median(np.abs(n_vals - med))) * 1.4826
    std = float(np.std(n_vals))
    # Robust scale floor prevents division-by-zero on constant normal metrics (e.g., error_rate=0)
    scale = max(iqr, mad, std, 1e-4)
    # Peak robust standardized shift (upper 90th percentile of fault window avoids single-tick noise)
    f_peak = float(np.percentile(np.abs(f_vals - med), 90))
    f_mean = float(np.abs(np.median(f_vals) - med))
    return float((0.65 * f_peak + 0.35 * f_mean) / scale)


def estimate_fault_onset_index(normal_series: np.ndarray, fault_series: np.ndarray, z_thresh: float = 3.0) -> Optional[int]:
    """Finds the earliest index in `fault_series` where a sustained shift >= z_thresh begins."""
    n_vals = np.asarray(normal_series, dtype=np.float64)
    f_vals = np.asarray(fault_series, dtype=np.float64)
    n_vals = n_vals[np.isfinite(n_vals)]
    if len(n_vals) < 3 or len(f_vals) == 0:
        return None
    med = float(np.median(n_vals))
    iqr = float(np.percentile(n_vals, 75) - np.percentile(n_vals, 25))
    scale = max(iqr, float(np.std(n_vals)), 1e-4)
    z = np.abs(f_vals - med) / scale
    hits = np.flatnonzero(np.isfinite(z) & (z >= z_thresh))
    if len(hits) == 0:
        return None
    return int(hits[0])


def build_call_graph(
    entities: Sequence[str],
    trace_edges: Optional[Dict[Tuple[str, str], float]] = None,
    use_teastore_prior: bool = True,
) -> nx.DiGraph:
    """Builds a directed caller -> callee service dependency graph."""
    g = nx.DiGraph()
    for eid in entities:
        g.add_node(eid)

    idx_by_svc: Dict[str, List[str]] = {}
    for eid in entities:
        svc = eid.split(":", 1)[-1]
        idx_by_svc.setdefault(svc, []).append(eid)

    if use_teastore_prior:
        for src_svc, dst_svc in DEFAULT_SERVICE_PRIOR_EDGES:
            for u in idx_by_svc.get(src_svc, []):
                for v in idx_by_svc.get(dst_svc, []):
                    if u != v:
                        g.add_edge(u, v, weight=0.5, source="prior")

    if trace_edges:
        for (u, v), w in trace_edges.items():
            if u in g and v in g and u != v and w > 0:
                prev = g[u][v]["weight"] if g.has_edge(u, v) else 0.0
                g.add_edge(u, v, weight=max(prev, float(w)), source="trace")

    return g


def causal_graph_pagerank(
    graph: nx.DiGraph,
    local_evidence: Dict[str, float],
    self_time_ratios: Optional[Dict[str, float]] = None,
    onset_precedence: Optional[Dict[str, float]] = None,
    damping: float = 0.55,
    max_iter: int = 40,
    sink_nodes: Optional[Sequence[str]] = None,
) -> Dict[str, float]:
    """Causal Random Walk with Restart on the directed call graph (caller -> callee).

    Intuition (MicroRank + DiagFusion + Causal Propagation):
      - When downstream service `v` fails (e.g., persistence / paymentservice / cartservice),
        upstream callers `u` (e.g., webui / frontend) ALSO appear anomalous in latency/errors.
      - Walking along directed edges `u -> v` (weighted by `call_weight(u,v) * evidence(v)`)
        transfers blame FROM affected callers TO their anomalous callees!
      - If a caller `u` has an anomalous callee `v` AND low exclusive self-time ratio
        (`self_time_ratios[u] < 0.4`), `u` transfers MORE probability mass downstream to `v`
        (preventing upstream victim entrypoints from stealing Rank #1!).
      - Conversely, if `u` is anomalous while ALL its callees are healthy (`evidence(v) ~ 0`),
        all mass stays on `u` (so frontend/webui faults stay localized to frontend/webui!).
    """
    nodes = list(graph.nodes())
    if not nodes:
        return {}

    n = len(nodes)
    idx = {u: i for i, u in enumerate(nodes)}

    # Base personalization vector from local evidence + onset precedence boost
    personal = np.zeros(n, dtype=np.float64)
    for i, u in enumerate(nodes):
        ev = max(0.0, float(local_evidence.get(u, 0.0)))
        prec = float(onset_precedence.get(u, 0.5)) if onset_precedence else 0.5
        personal[i] = ev * (0.75 + 0.50 * prec)

    p_sum = float(personal.sum())
    if p_sum <= 1e-12:
        return {u: 1.0 / n for u in nodes}
    personal /= p_sum

    # Build row-stochastic causal transition matrix T (from caller i -> anomalous callee j)
    # Anti-sink-hijacking guard (discovered in live 3-cluster testing):
    # High in-degree shared infrastructure nodes (e.g., teastore-registry / service discovery)
    # called by all services must NEVER steal PageRank mass when they are healthy!
    max_ev = max((max(0.0, float(local_evidence.get(u, 0.0))) for u in nodes), default=0.0)
    active_callee_floor = max(0.05 * max_ev, 0.25) if max_ev > 1.5 else max(0.05 * max_ev, 1e-3)
    sink_set = set(sink_nodes or ())

    trans = np.zeros((n, n), dtype=np.float64)
    for i, u in enumerate(nodes):
        ev_u = max(0.0, float(local_evidence.get(u, 0.0)))
        if u in sink_set:
            # Structural traffic-conservation anomaly (blackhole / amplification) originates on u
            # itself and must never diffuse downstream onto healthy callees!
            trans[i, i] = 1.0
            continue
        out_edges = list(graph.out_edges(u, data=True))
        downstream_weights = []
        for _, v, edata in out_edges:
            ev_v = max(0.0, float(local_evidence.get(v, 0.0)))
            if ev_v < active_callee_floor:
                continue
            w_edge = max(0.1, float(edata.get("weight", 1.0)))
            downstream_weights.append((idx[v], math.log1p(w_edge) * ev_v))

        if not downstream_weights:
            # Causal sink (leaf service or all callees healthy): retain mass on self!
            trans[i, i] = 1.0
        else:
            # Self-retention shrinks when caller has low exclusive self-time or strongly anomalous callee
            sr = float(self_time_ratios.get(u, 0.5)) if self_time_ratios else 0.5
            max_child_ev = max(w for _, w in downstream_weights)
            # If caller has a strongly anomalous callee and low self-time, forward ~80% of mass
            self_keep = float(np.clip(0.15 + 0.55 * sr * (ev_u / max(ev_u + max_child_ev, 1e-6)), 0.08, 0.65))
            trans[i, i] = self_keep
            rem = 1.0 - self_keep
            tot_dw = sum(w for _, w in downstream_weights)
            for j, w in downstream_weights:
                trans[i, j] += rem * (w / max(tot_dw, 1e-12))

    # Power iteration: r = (1 - d) * personal + d * (r @ T)
    r = personal.copy()
    for _ in range(max_iter):
        r_next = (1.0 - damping) * personal + damping * (r @ trans)
        if np.abs(r_next - r).sum() < 1e-8:
            r = r_next
            break
        r = r_next

    r_sum = float(r.sum())
    if r_sum > 1e-12:
        r /= r_sum
    return {nodes[i]: float(r[i]) for i in range(n)}


def classify_fault_mechanism(
    cf_attr: Dict[str, float],
    raw_metrics: Dict[str, float],
    z_map: Dict[str, float],
    trace_wan_ms: float = 0.0,
    trace_db_ms: float = 0.0,
    trace_self_ms: float = 0.0,
    log_result: Optional[Dict[str, object]] = None,
    novelty_threshold: float = 0.42,
    probe_ok: bool = True,
    model_alert: bool = True,
    silent_log_only: bool = False,
    traffic_conservation: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    """Classifies root-cause fault type via normalized multimodal prototype cosine similarity
    with physical plausibility guards.
    """
    if not probe_ok and not model_alert:
        return {
            "fault_type": "SERVICE_AVAILABILITY_OUTAGE",
            "confidence_pct": 95.0,
            "novelty_distance": 0.05,
            "probabilities": {"SERVICE_AVAILABILITY_OUTAGE": 0.95},
            "embedding": [0.0] * len(_PROTOTYPE_KEYS),
        }

    # Subtract DB span time from caller's server self-time so SQL waits are not double-counted as CPU self-exec
    non_db_self_ms = max(0.0, trace_self_ms - trace_db_ms) if trace_db_ms >= 50.0 else trace_self_ms
    total_trace_ms = max(1.0, trace_wan_ms + trace_db_ms + non_db_self_ms)
    wan_share = float(np.clip(trace_wan_ms / max(55.0, total_trace_ms), 0.0, 1.0)) if trace_wan_ms >= 48.0 else 0.0
    db_share = float(np.clip(trace_db_ms / max(80.0, total_trace_ms), 0.0, 1.0)) if trace_db_ms >= 70.0 else 0.0
    self_share = float(np.clip(non_db_self_ms / max(100.0, total_trace_ms), 0.0, 1.0)) if non_db_self_ms >= 50.0 else 0.0

    log_tags = (log_result or {}).get("semantic_tags", {}) if isinstance(log_result, dict) else {}
    log_score = float((log_result or {}).get("log_anomaly_score", 0.0)) if isinstance(log_result, dict) else 0.0
    log_oom_gc = min(1.0, (log_tags.get("OOM_MEMORY", 0) + log_tags.get("GC_PRESSURE", 0)) / 3.0)
    log_db = min(1.0, log_tags.get("DB_ERROR_LOCK", 0) / 2.0)
    log_net = min(1.0, log_tags.get("NETWORK_TIMEOUT", 0) / 2.0)
    log_5xx_exc = min(1.0, (log_tags.get("HTTP_5XX", 0) + log_tags.get("CODE_EXCEPTION", 0)) / 2.0)

    tc = traffic_conservation if isinstance(traffic_conservation, dict) else {}
    tc_breached = bool(tc.get("breached", False))
    tc_dir = str(tc.get("direction", "NORMAL"))
    tc_abs_z = float(tc.get("abs_z", 0.0))
    qps_cons_surge = float(np.clip(tc_abs_z / 6.0, 0.0, 1.0)) if (tc_breached and tc_dir == "AMPLIFICATION") else 0.0
    qps_cons_drop = float(np.clip(tc_abs_z / 6.0, 0.0, 1.0)) if (tc_breached and tc_dir == "BLACKHOLE") else 0.0

    # Combine counterfactual attribution with clipped positive z-evidence for robust classification
    def _feat_sig(name: str) -> float:
        a = float(cf_attr.get(name, 0.0))
        z = max(0.0, float(z_map.get(name, 0.0))) / 5.0
        return float(np.clip(0.65 * min(1.0, a * 2.2) + 0.35 * min(1.0, z), 0.0, 1.0))

    obs_vec = np.array([
        _feat_sig("server_latency_p95"),
        _feat_sig("client_latency_p95"),
        _feat_sig("error_rate_5xx"),
        _feat_sig("max_pod_cpu_pct"),
        _feat_sig("max_pod_ram_pct"),
        _feat_sig("ram_floor_2m_pct"),
        _feat_sig("gc_pause_rate"),
        wan_share,
        db_share,
        self_share,
        log_oom_gc,
        log_db,
        log_net,
        log_5xx_exc if log_5xx_exc > 0 else (0.5 if log_score >= 2.0 else 0.0),
        qps_cons_surge,
        qps_cons_drop,
    ], dtype=np.float64)

    obs_norm = float(np.linalg.norm(obs_vec))
    if obs_norm < 1e-6:
        return {
            "fault_type": "UNKNOWN_NOVEL_FAULT",
            "confidence_pct": 0.0,
            "novelty_distance": 1.0,
            "probabilities": {},
            "embedding": obs_vec.tolist(),
        }

    raw_ram_floor = float(raw_metrics.get("ram_floor_2m_pct", 0.0))
    raw_ram_max = float(raw_metrics.get("max_pod_ram_pct", 0.0))
    raw_gc = float(raw_metrics.get("gc_pause_rate", 0.0))
    raw_cpu = float(raw_metrics.get("max_pod_cpu_pct", 0.0))
    raw_5xx = float(raw_metrics.get("error_rate_5xx", 0.0))
    z_cpu = float(z_map.get("max_pod_cpu_pct", 0.0))
    z_qps = float(z_map.get("qps", 0.0))

    sims: Dict[str, float] = {}
    for ftype, proto in FAULT_PROTOTYPES.items():
        p_norm = float(np.linalg.norm(proto))
        sim = float(np.dot(obs_vec, proto) / max(obs_norm * p_norm, 1e-9))
        # Physical grounding boosts for direct causal evidence
        if ftype == "CROSS_CLOUD_WAN_DELAY" and wan_share >= 0.65:
            sim += 0.25
        elif ftype == "DATABASE_BOTTLENECK" and db_share >= 0.65:
            sim += 0.25
        elif ftype == "MEMORY_LEAK_GC_STALL":
            if raw_ram_floor >= 75.0 and raw_gc >= 0.03:
                sim += 0.20
            elif raw_ram_floor < 60.0 and raw_ram_max < 78.0 and raw_gc < 0.015 and log_oom_gc < 0.30:
                # Physical veto: cannot diagnose memory leak / GC stall when RAM is normal and GC is ~0
                sim -= 0.60
        elif ftype == "SERVICE_CPU_BOTTLENECK":
            if raw_cpu >= 82.0:
                sim += 0.20
            elif raw_cpu >= 30.0 and z_cpu >= 2.4 and z_qps <= 0.75:
                # Stealth low-QPS CPU contention (crypto-miner / runaway thread below 85% static rule!)
                sim += 0.24
            elif raw_cpu < 30.0 and non_db_self_ms < 150.0 and z_cpu < 2.2:
                # Physical veto: cannot diagnose CPU bottleneck on an idle pod
                sim -= 0.60
        elif ftype == "HTTP_5XX_APPLICATION_ERROR":
            if raw_5xx >= 0.15:
                sim += 0.22
            elif raw_5xx < 0.01 and log_5xx_exc < 0.30:
                sim -= 0.50
        elif ftype == "SILENT_LOG_EXCEPTION_STORM" and silent_log_only:
            sim += 0.40
        elif ftype == "TRAFFIC_AMPLIFICATION_STORM":
            if tc_breached and tc_dir == "AMPLIFICATION":
                sim += 0.42
            else:
                sim -= 0.55
        elif ftype == "SILENT_TRAFFIC_BLACKHOLE":
            if tc_breached and tc_dir == "BLACKHOLE":
                sim += 0.45
            else:
                sim -= 0.60
        sims[ftype] = sim

    # Temperature-scaled softmax over similarities
    temp = 0.18
    max_s = max(sims.values())
    exps = {k: math.exp((v - max_s) / temp) for k, v in sims.items()}
    tot_e = sum(exps.values())
    probs = {k: round(v / max(tot_e, 1e-12), 4) for k, v in sorted(exps.items(), key=lambda kv: kv[1], reverse=True)}

    top_type, top_sim = max(sims.items(), key=lambda kv: kv[1])
    raw_cos = float(np.dot(obs_vec, FAULT_PROTOTYPES[top_type]) / max(obs_norm * np.linalg.norm(FAULT_PROTOTYPES[top_type]), 1e-9))
    novelty_dist = round(max(0.0, 1.0 - raw_cos), 4)

    if raw_cos < novelty_threshold and top_sim < novelty_threshold + 0.15:
        top_type = "UNKNOWN_NOVEL_FAULT"
        conf_pct = round((1.0 - novelty_dist) * 100.0, 1)
    else:
        conf_pct = round(probs.get(top_type, 0.5) * 100.0, 1)

    return {
        "fault_type": top_type,
        "confidence_pct": conf_pct,
        "novelty_distance": novelty_dist,
        "probabilities": probs,
        "embedding": [round(float(x), 4) for x in obs_vec],
    }


class MultimodalCausalRCAEngine:
    """End-to-end Graph-Causal Multimodal Root Cause Localization Engine (V4).

    Tracks streaming onset timestamps per entity and performs joint Metric + Trace + Log
    causal localization + zero-leakage feature attribution + fault-type classification.
    """

    def __init__(self, use_teastore_prior: bool = True, damping: float = 0.55):
        self.use_teastore_prior = use_teastore_prior
        self.damping = damping
        # Tracks first anomaly onset timestamp per entity within the active incident
        self.onset_timestamps: Dict[str, float] = {}

    def update_onsets(self, entity_breached: Dict[str, bool], now: float, incident_active: bool) -> None:
        if not incident_active:
            self.onset_timestamps.clear()
            return
        for eid, breached in entity_breached.items():
            if breached and eid not in self.onset_timestamps:
                self.onset_timestamps[eid] = float(now)

    def localize(
        self,
        entity_results: Dict[str, Dict],
        features: Sequence[str],
        trace_summary: Optional[Dict] = None,
        log_results: Optional[Dict[str, Dict]] = None,
        trace_edges: Optional[Dict[Tuple[str, str], float]] = None,
        now: Optional[float] = None,
        probe_ok: bool = True,
        model_alert: bool = True,
        silent_log_entities: Optional[Sequence[str]] = None,
        traffic_conservation_map: Optional[Dict[str, Dict]] = None,
        martingale_map: Optional[Dict[str, Dict]] = None,
    ) -> Dict[str, object]:
        """Produces ranked root-cause entities, causal propagation path, zero-leakage
        counterfactual metric attributions, distilled logs, and classified fault mechanism.
        """
        trace_summary = trace_summary or {}
        log_results = log_results or {}
        traffic_conservation_map = traffic_conservation_map or {}
        martingale_map = martingale_map or {}
        entities = sorted(entity_results.keys())
        if not entities:
            return {
                "root_cause_entity": None,
                "fault_type": "NONE",
                "confidence_pct": 0.0,
                "ranked_entities": [],
                "causal_chain": [],
                "counterfactual_metrics": [],
                "distilled_logs": [],
                "causes": [],
            }

        # 1. Build dynamic call graph from live Tempo traces (+ optional structural prior)
        # Extract caller->callee edges from trace_summary if present
        derived_edges = dict(trace_edges or {})
        for edge_str, weight in trace_summary.get("call_edges", {}).items():
            if "->" in edge_str:
                u, v = edge_str.split("->", 1)
                derived_edges[(u.strip(), v.strip())] = max(derived_edges.get((u.strip(), v.strip()), 0.0), float(weight))
        graph = build_call_graph(entities, trace_edges=derived_edges, use_teastore_prior=self.use_teastore_prior)

        # 2. Compute per-entity local multimodal evidence & self-time ratios
        local_evidence: Dict[str, float] = {}
        self_time_ratios: Dict[str, float] = {}
        onset_precedence: Dict[str, float] = {}

        if self.onset_timestamps:
            t_min = min(self.onset_timestamps.values())
            t_max = max(self.onset_timestamps.values())
            span = max(10.0, t_max - t_min)
            for eid in entities:
                if eid in self.onset_timestamps:
                    onset_precedence[eid] = float(1.0 - (self.onset_timestamps[eid] - t_min) / span)
                else:
                    onset_precedence[eid] = 0.2
        else:
            onset_precedence = {eid: 0.5 for eid in entities}

        db_entity = trace_summary.get("db_entity") or ""
        db_ms = float(trace_summary.get("db_time_ms", 0.0))
        self_times = trace_summary.get("self_times", {})
        server_times = trace_summary.get("server_times", {})

        for eid, res in entity_results.items():
            # Primary metric anomaly score (V4 STGAT score or V3 MSE fallback)
            m_score = float(res.get("stgat_score", res.get("mse", 0.0)))
            # Normalize extreme V3 MSE safely if called in hybrid mode
            m_norm = math.log1p(max(0.0, m_score)) if m_score > 10.0 else max(0.0, m_score)

            # Local log anomaly evidence (from Loki Drain analyzer)
            l_res = log_results.get(eid, {})
            l_score = float(l_res.get("log_anomaly_score", 0.0))

            # Trace exclusive self-time ratio (low ratio -> caller waiting on downstream callee!)
            s_ms = float(self_times.get(eid, 0.0))
            tot_ms = float(server_times.get(eid, 0.0))
            if tot_ms > 5.0:
                sr = float(np.clip(s_ms / tot_ms, 0.05, 1.0))
            else:
                # Infer from client_latency vs server_latency when traces absent
                raw = res.get("raw", {})
                srv_l = float(raw.get("server_latency_p95", 0.0))
                cli_l = float(raw.get("client_latency_p95", 0.0))
                sr = float(np.clip((srv_l - 0.7 * cli_l) / max(srv_l, 1e-4), 0.15, 1.0)) if srv_l > 0.05 else 0.6
            self_time_ratios[eid] = sr

            # Intrinsic local bottleneck bonus (DB span on caller, high CPU/RAM/GC/5xx directly on entity)
            raw = res.get("raw", {})
            intrinsic_boost = 0.0
            if eid == db_entity and db_ms >= 80.0:
                intrinsic_boost += 2.2
            if raw.get("max_pod_cpu_pct", 0.0) >= 80.0:
                intrinsic_boost += 1.2
            if raw.get("ram_floor_2m_pct", 0.0) >= 72.0 and raw.get("gc_pause_rate", 0.0) >= 0.02:
                intrinsic_boost += 1.5
            if raw.get("error_rate_5xx", 0.0) >= 0.10:
                intrinsic_boost += 1.0

            # V4.5 Graph Traffic Conservation & Sequential Martingale Evidence:
            # Surfaces stealth blackholes / amplification storms (where metric MSE is ~0!)
            # and persistent below-SLO subtle degradations cleanly into Causal PageRank!
            tc_info = traffic_conservation_map.get(eid) or res.get("traffic_conservation") or {}
            tc_boost = 0.0
            if tc_info.get("breached"):
                tc_boost = min(8.0, 2.5 + 0.65 * float(tc_info.get("abs_z", 0.0)))

            mg_info = martingale_map.get(eid) or res.get("martingale") or {}
            mg_boost = 0.0
            if mg_info.get("subtle_shift_detected"):
                mg_boost = min(4.0, 0.35 * float(mg_info.get("log_wealth", 0.0)))

            # Multimodal evidence for entity eid
            local_evidence[eid] = max(0.0, m_norm + 0.55 * l_score + intrinsic_boost + tc_boost + mg_boost)

        # 3. Run Causal Graph PageRank (caller -> anomalous callee propagation!)
        tc_sink_nodes = [
            eid for eid in entities
            if (traffic_conservation_map.get(eid) or entity_results[eid].get("traffic_conservation") or {}).get("breached")
        ]
        causal_scores = causal_graph_pagerank(
            graph=graph,
            local_evidence=local_evidence,
            self_time_ratios=self_time_ratios,
            onset_precedence=onset_precedence,
            damping=self.damping,
            sink_nodes=tc_sink_nodes,
        )

        ranked = sorted(
            [
                {
                    "entity": eid,
                    "causal_score": round(float(causal_scores.get(eid, 0.0)), 4),
                    "metric_score": round(float(entity_results[eid].get("stgat_score", entity_results[eid].get("mse", 0.0))), 4),
                    "log_score": round(float(log_results.get(eid, {}).get("log_anomaly_score", 0.0)), 4),
                    "self_time_ratio": round(float(self_time_ratios.get(eid, 0.5)), 3),
                    "onset_precedence": round(float(onset_precedence.get(eid, 0.5)), 3),
                }
                for eid in entities
            ],
            key=lambda x: x["causal_score"],
            reverse=True,
        )

        root_eid = ranked[0]["entity"]
        # During a pure availability outage (entrypoint scaled to 0 / probe FAIL, no model breach),
        # localize directly to the unreachable entrypoint rather than residual noise on another pod.
        if not probe_ok and not model_alert:
            for cand in entities:
                if cand.endswith(":teastore-webui") or cand.endswith(":frontend"):
                    root_eid = cand
                    break
        root_res = entity_results[root_eid]
        root_raw = root_res.get("raw", {})
        root_z = {features[i]: float(root_res["z_vec"][i]) for i in range(len(features))} if "z_vec" in root_res else {}

        # 4. Zero-Leakage Counterfactual Feature Attribution for root_eid
        cf_vec = root_res.get("counterfactual_attr")
        if cf_vec is not None and len(cf_vec) == len(features):
            cf_map = {features[i]: round(float(cf_vec[i]), 4) for i in range(len(features))}
        else:
            # Fallback if called without STGAT counterfactual vector
            fl = root_res.get("feat_losses", np.zeros(len(features)))
            tot = float(np.sum(np.maximum(0.0, fl)))
            cf_map = {features[i]: round(float(max(0.0, fl[i]) / max(tot, 1e-6)), 4) for i in range(len(features))}

        top_cf_metrics = [
            {"feature": f, "attribution_pct": round(w * 100.0, 1), "z_score": round(root_z.get(f, 0.0), 2), "raw": round(float(root_raw.get(f, 0.0)), 4)}
            for f, w in sorted(cf_map.items(), key=lambda kv: kv[1], reverse=True)
            if w >= 0.08
        ][:3]

        # 5. Extract Trace WAN / DB / Self context for root_eid and cluster
        wan_links = trace_summary.get("wan_links", {})
        top_wan_link, top_wan_ms = ("", 0.0)
        if wan_links:
            top_wan_link, top_wan_ms = max(wan_links.items(), key=lambda kv: kv[1])
        cpu_saturated_any = any(
            r.get("raw", {}).get("max_pod_cpu_pct", 0.0) >= 85.0 for r in entity_results.values()
        )
        # Suppress WAN attribution if client/target CPU is saturated (same physical safeguard as V3)
        wan_valid = top_wan_ms >= 50.0 and not cpu_saturated_any

        # Spanmetrics WAN physics fallback: when Tempo drops slow cross-cloud spans during heavy
        # OR gray WAN delay, `client_latency_p95 - server_latency_p95 >= 65ms` with fast server (<= 55ms)
        # and elevated client_latency z-score (>= 2.0) proves cross-cloud transit delay!
        # Guard: do NOT misattribute local stealth CPU contention (CPU >= 30%, z >= 2.2) OR
        # call-graph traffic conservation anomalies (amplification / blackhole) to WAN!
        root_tc = traffic_conservation_map.get(root_eid) or root_res.get("traffic_conservation") or {}
        inferred_wan_ms = 0.0
        inferred_wan_entity = ""
        root_cpu_elevated = (
            float(root_raw.get("max_pod_cpu_pct", 0.0)) >= 30.0
            and float(root_z.get("max_pod_cpu_pct", 0.0)) >= 2.2
        )
        if (
            not wan_valid
            and not cpu_saturated_any
            and not root_cpu_elevated
            and not root_tc.get("breached")
            and db_ms < 80.0
        ):
            cli_s = float(root_raw.get("client_latency_p95", 0.0))
            srv_s = float(root_raw.get("server_latency_p95", 0.0))
            cli_z = float(root_z.get("client_latency_p95", 0.0))
            if (cli_s - srv_s) >= 0.065 and srv_s <= 0.055 and cli_z >= 2.0 and root_raw.get("gc_pause_rate", 0.0) < 0.03:
                inferred_wan_ms = (cli_s - srv_s) * 1000.0
                inferred_wan_entity = root_eid
                wan_valid = True

        effective_wan_ms = top_wan_ms if top_wan_ms >= 50.0 else inferred_wan_ms
        root_db_ms = db_ms if (db_ms >= 80.0 and (not db_entity or db_entity == root_eid)) else 0.0
        root_self_ms = float(self_times.get(root_eid, root_raw.get("server_latency_p95", 0.0) * 1000.0))
        root_score = float(root_res.get("stgat_score", root_res.get("mse", 0.0)))
        root_conf = root_res.get("conformal", {})
        root_mg = martingale_map.get(root_eid) or root_res.get("martingale") or {}
        is_silent_log_only = bool(
            silent_log_entities
            and root_eid in silent_log_entities
            and not root_conf.get("breached", False)
            and root_score < float(root_conf.get("threshold", 5.0))
        )

        # 6. Fault-Type Classification via Multimodal Prototype Embedding
        fault_cls = classify_fault_mechanism(
            cf_attr=cf_map,
            raw_metrics=root_raw,
            z_map=root_z,
            trace_wan_ms=effective_wan_ms if wan_valid else 0.0,
            trace_db_ms=root_db_ms,
            trace_self_ms=root_self_ms,
            log_result=log_results.get(root_eid),
            probe_ok=probe_ok,
            model_alert=model_alert,
            silent_log_only=is_silent_log_only,
            traffic_conservation=root_tc,
        )

        # 7. Construct Explicit Causal Propagation Chain (Root Cause -> Affected Upstream Callers)
        causal_chain: List[str] = []
        if fault_cls["fault_type"] == "DATABASE_BOTTLENECK":
            db_tgt = trace_summary.get("db_target") or "MariaDB"
            causal_chain.append(f"db:{db_tgt} (T_DB={db_ms:.0f}ms)")
        elif fault_cls["fault_type"] == "CROSS_CLOUD_WAN_DELAY":
            loc = trace_summary.get("wan_localization")
            if loc:
                causal_chain.append(f"wan:{loc['cloud']}_egress")
            elif top_wan_link:
                causal_chain.append(f"wan:{top_wan_link.split(' (', 1)[0]} ({top_wan_ms:.0f}ms)")
            elif inferred_wan_ms >= 65.0:
                causal_chain.append(f"wan:cross-cloud ({inferred_wan_ms:.0f}ms inferred)")
        elif fault_cls["fault_type"] == "TRAFFIC_AMPLIFICATION_STORM":
            causal_chain.append(
                f"graph_conservation:amplification ({root_tc.get('observed_qps', 0):.1f} vs exp {root_tc.get('expected_qps', 0):.1f} QPS)"
            )
        elif fault_cls["fault_type"] == "SILENT_TRAFFIC_BLACKHOLE":
            causal_chain.append(
                f"graph_conservation:blackhole ({root_tc.get('observed_qps', 0):.1f} vs exp {root_tc.get('expected_qps', 0):.1f} QPS)"
            )
        causal_chain.append(f"{root_eid} [ROOT_CAUSE]")

        # Find anomalous callers depending on root_eid (upstream symptoms)
        anomalous_callers = []
        for caller in graph.predecessors(root_eid):
            c_score = float(entity_results.get(caller, {}).get("stgat_score", entity_results.get(caller, {}).get("mse", 0.0)))
            if c_score > 0.8:
                anomalous_callers.append((caller, c_score))
        anomalous_callers.sort(key=lambda x: x[1], reverse=True)
        for caller, _ in anomalous_callers[:2]:
            causal_chain.append(f"{caller} [CASCADING_SYMPTOM]")

        # 8. Distilled Log Evidence (root entity first, then any other entity with high log anomaly)
        distilled_logs = []
        for ent_info in ranked[:3]:
            eid = ent_info["entity"]
            for tpl in log_results.get(eid, {}).get("distilled_templates", []):
                distilled_logs.append({"entity": eid, **tpl})
        distilled_logs.sort(key=lambda d: d.get("rank_score", 0.0), reverse=True)
        distilled_logs = distilled_logs[:3]

        # 9. Human-readable & backward-compatible RCA cause strings (matching existing test contracts!)
        causes: List[str] = []
        wan_loc = trace_summary.get("wan_localization")
        if wan_loc and wan_valid:
            delayed = ", ".join(f"{lk.split(' (', 1)[0]}={ms:.0f}ms" for lk, ms in wan_loc["delayed"].items())
            healthy = ", ".join(lk.split(" (", 1)[0] for lk in wan_loc.get("healthy_rtt", {}))
            causes.append(
                f"[CROSS_CLOUD_WAN_DELAY] localized_cloud={wan_loc['cloud']} "
                f"(delayed: {delayed}; healthy round-trips: {healthy or 'none'})"
            )
        if wan_valid and top_wan_link and top_wan_ms >= 50.0:
            ev = trace_summary.get("wan_evidence", {}).get(top_wan_link)
            detail = f", trace_age={ev['age_seconds']:.0f}s" if ev else ""
            causes.append(f"[CROSS_CLOUD_WAN_DELAY] {top_wan_link} (T_WAN={top_wan_ms:.0f}ms{detail})")
        elif wan_valid and inferred_wan_ms >= 65.0:
            cli_ms = float(root_raw.get("client_latency_p95", 0.0)) * 1000.0
            srv_ms = float(root_raw.get("server_latency_p95", 0.0)) * 1000.0
            causes.append(
                f"[CROSS_CLOUD_WAN_DELAY] cross-cloud->({inferred_wan_entity}) "
                f"(T_WAN_inferred={inferred_wan_ms:.0f}ms, client_p95={cli_ms:.0f}ms, server_p95={srv_ms:.0f}ms)"
            )
        if db_ms >= 80.0:
            db_ev = trace_summary.get("db_evidence")
            d_ent = (db_ev.get("entity") if db_ev else None) or db_entity or "azure:teastore-persistence"
            d_tgt = (db_ev.get("target") if db_ev else None) or trace_summary.get("db_target") or "MariaDB"
            detail = f", trace_age={db_ev['age_seconds']:.0f}s" if db_ev else ""
            causes.append(f"[DATABASE_BOTTLENECK] {d_ent} -> {d_tgt} (T_DB={db_ms:.0f}ms{detail})")

        ft = fault_cls["fault_type"]
        if ft == "SERVICE_AVAILABILITY_OUTAGE":
            causes.append(
                f"[SERVICE_AVAILABILITY_OUTAGE] {root_eid} (end-to-end probe unreachable, conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "MEMORY_LEAK_GC_STALL":
            causes.append(
                f"[MEMORY_LEAK_GC_STALL] {root_eid} "
                f"(RAM_Floor={root_raw.get('ram_floor_2m_pct', 0.0):.1f}%, GC={root_raw.get('gc_pause_rate', 0.0):.3f}s/s, "
                f"conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "SERVICE_CPU_BOTTLENECK":
            causes.append(
                f"[SERVICE_CPU_BOTTLENECK] {root_eid} "
                f"(CPU={root_raw.get('max_pod_cpu_pct', 0.0):.1f}%, T_self={root_self_ms:.0f}ms, "
                f"conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "HTTP_5XX_APPLICATION_ERROR":
            causes.append(
                f"[HTTP_5XX_APPLICATION_ERROR] {root_eid} "
                f"(5xx={root_raw.get('error_rate_5xx', 0.0):.2f}/s, conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "SILENT_LOG_EXCEPTION_STORM":
            causes.append(
                f"[SILENT_LOG_EXCEPTION_STORM] {root_eid} "
                f"(LogScore={log_results.get(root_eid, {}).get('log_anomaly_score', 0.0):.2f}, conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "TRAFFIC_AMPLIFICATION_STORM":
            causes.append(
                f"[TRAFFIC_AMPLIFICATION_STORM] {root_eid} "
                f"(obs_qps={root_tc.get('observed_qps', 0.0):.1f}/s vs peer_expected={root_tc.get('expected_qps', 0.0):.1f}/s, "
                f"cons_z={root_tc.get('signed_z', 0.0):+.1f}, conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "SILENT_TRAFFIC_BLACKHOLE":
            causes.append(
                f"[SILENT_TRAFFIC_BLACKHOLE] {root_eid} "
                f"(obs_qps={root_tc.get('observed_qps', 0.0):.1f}/s vs peer_expected={root_tc.get('expected_qps', 0.0):.1f}/s, "
                f"cons_z={root_tc.get('signed_z', 0.0):+.1f}, conf={fault_cls['confidence_pct']:.0f}%)"
            )
        elif ft == "SUBTLE_CORRELATION_DEGRADATION":
            mg_txt = f", Martingale={root_mg.get('log_wealth', 0.0):.2f}" if root_mg.get("subtle_shift_detected") else ""
            causes.append(
                f"[SUBTLE_CORRELATION_DEGRADATION] {root_eid} "
                f"(score={root_score:.2f}{mg_txt}, conf={fault_cls['confidence_pct']:.0f}%)"
            )

        for cm in top_cf_metrics[:2]:
            causes.append(f"[{root_eid}] {cm['feature']} (counterfactual_attr={cm['attribution_pct']:.0f}%, z={cm['z_score']:+.1f})")

        # Surface simultaneous co-active stealth faults on OTHER entities (e.g., dual-entity
        # blackhole/CPU miner on recommender + traffic amplification on persistence at once!)
        co_active_entities: List[Dict[str, object]] = []
        for ent_info in ranked[1:]:
            sec_eid = ent_info["entity"]
            sec_res = entity_results.get(sec_eid, {})
            sec_tc = traffic_conservation_map.get(sec_eid) or sec_res.get("traffic_conservation") or {}
            sec_mg = martingale_map.get(sec_eid) or sec_res.get("martingale") or {}
            sec_conf = sec_res.get("conformal", {})
            sec_ftype = None
            if sec_tc.get("breached"):
                sec_ftype = (
                    "TRAFFIC_AMPLIFICATION_STORM"
                    if sec_tc.get("direction") == "AMPLIFICATION"
                    else "SILENT_TRAFFIC_BLACKHOLE"
                )
                causes.append(
                    f"[CO_ACTIVE:{sec_ftype}] {sec_eid} "
                    f"(obs_qps={sec_tc.get('observed_qps', 0.0):.1f}/s vs peer_expected={sec_tc.get('expected_qps', 0.0):.1f}/s, "
                    f"cons_z={sec_tc.get('signed_z', 0.0):+.1f})"
                )
            elif sec_mg.get("subtle_shift_detected") or (sec_conf.get("breached") and sec_res.get("sustained")):
                sec_raw = sec_res.get("raw", {})
                sec_z = (
                    {features[i]: float(sec_res["z_vec"][i]) for i in range(len(features))}
                    if "z_vec" in sec_res
                    else {}
                )
                if sec_raw.get("max_pod_cpu_pct", 0.0) >= 30.0 and sec_z.get("max_pod_cpu_pct", 0.0) >= 2.4:
                    sec_ftype = "SERVICE_CPU_BOTTLENECK"
                else:
                    sec_ftype = "SUBTLE_CORRELATION_DEGRADATION"
                causes.append(
                    f"[CO_ACTIVE:{sec_ftype}] {sec_eid} "
                    f"(score={float(sec_res.get('stgat_score', sec_res.get('mse', 0.0))):.2f})"
                )
            if sec_ftype:
                co_active_entities.append({
                    "entity": sec_eid,
                    "fault_type": sec_ftype,
                    "causal_score": ent_info["causal_score"],
                })

        # Deduplicate preserving order
        deduped = []
        for c in causes:
            if c not in deduped:
                deduped.append(c)

        return {
            "root_cause_entity": root_eid,
            "co_active_entities": co_active_entities,
            "fault_type": fault_cls["fault_type"],
            "confidence_pct": fault_cls["confidence_pct"],
            "novelty_distance": fault_cls["novelty_distance"],
            "fault_probabilities": fault_cls["probabilities"],
            "fault_embedding": fault_cls["embedding"],
            "ranked_entities": ranked,
            "causal_chain": causal_chain,
            "counterfactual_metrics": top_cf_metrics,
            "distilled_logs": distilled_logs,
            "causes": deduped[:6],
        }


def localize_multimodal_rcaeval_case(
    metrics_df,
    inject_time: float,
    logs_df=None,
    traces_df=None,
    use_metrics: bool = True,
    use_logs: bool = True,
    use_traces: bool = True,
    use_causal_graph: bool = True,
    window_before_s: float = 300.0,
    window_after_s: float = 180.0,
) -> Dict[str, object]:
    """General-purpose Multimodal Graph-Causal RCA for external microservice benchmarks (RCAEval).

    Demonstrates that the EXACT SAME algorithmic principles (BARO robust change-point +
    Drain log template lift + Trace call-graph self-time/error + Causal Graph PageRank)
    generalize zero-shot to completely unseen systems (Online Boutique, Sock Shop, Train Ticket)!
    """
    from models.log_intelligence import LogAnomalyAnalyzer

    # 1. Extract services and metric columns (RCAEval format: "<service>_<metric>")
    time_col = "time" if "time" in metrics_df.columns else metrics_df.columns[0]
    ts = metrics_df[time_col].to_numpy(dtype=np.float64)
    norm_mask = (ts >= inject_time - window_before_s) & (ts < inject_time - 5.0)
    fault_mask = (ts >= inject_time) & (ts <= inject_time + window_after_s)
    if norm_mask.sum() < 10:
        norm_mask = ts < inject_time
    if fault_mask.sum() < 5:
        fault_mask = ts >= inject_time

    # Known non-service / infrastructure suffixes to group metrics by service name
    svc_metrics: Dict[str, List[str]] = {}
    for col in metrics_df.columns:
        if col == time_col:
            continue
        # RCAEval naming: "<service>_cpu", "<service>_mem", "<service>_latency-50", "<service>_latency-90",
        # "<service>_error", "<service>_diskio", "<service>_socket", "<service>_workload"
        if "_" not in col:
            continue
        svc, mname = col.split("_", 1)
        if svc in ("node", "cluster", "system"):
            continue
        svc_metrics.setdefault(svc, []).append(col)

    services = sorted(svc_metrics.keys())
    if not services:
        return {"ranked_services": [], "scores": {}}

    # 2. Metric Channel: BARO robust change-point shift + temporal onset precedence
    metric_scores: Dict[str, float] = {s: 0.0 for s in services}
    onset_indices: Dict[str, Optional[int]] = {s: None for s in services}
    top_metric_per_svc: Dict[str, Tuple[str, float]] = {}

    if use_metrics:
        for svc, cols in svc_metrics.items():
            col_scores = []
            best_onset = None
            for col in cols:
                vals = metrics_df[col].to_numpy(dtype=np.float64)
                n_v = vals[norm_mask]
                f_v = vals[fault_mask]
                sc = robust_change_point_score(n_v, f_v)
                if math.isfinite(sc):
                    # Weight intrinsic resource/error/socket/disk metrics slightly higher than pure latency
                    # because latency propagates upstream while CPU/mem/disk/socket stay localized at root cause!
                    mtype = col.split("_", 1)[1].lower()
                    intrinsic_w = 1.25 if any(k in mtype for k in ("cpu", "mem", "disk", "socket", "error")) else 0.90
                    col_scores.append((col, sc * intrinsic_w))
                    if sc >= 3.5:
                        on_i = estimate_fault_onset_index(n_v, f_v, z_thresh=3.5)
                        if on_i is not None and (best_onset is None or on_i < best_onset):
                            best_onset = on_i
            col_scores.sort(key=lambda x: x[1], reverse=True)
            if col_scores:
                # Top-2 robust shift pooling (prevents dilution across many metrics!)
                top2 = [s for _, s in col_scores[:2]]
                metric_scores[svc] = float(0.75 * top2[0] + 0.25 * (top2[1] if len(top2) > 1 else top2[0]))
                top_metric_per_svc[svc] = col_scores[0]
            onset_indices[svc] = best_onset

    # Normalize metric scores safely via log1p compression so extreme single spikes don't swamp log/trace
    m_max = max(metric_scores.values(), default=1.0)
    metric_norm = {s: math.log1p(max(0.0, v)) / max(math.log1p(max(m_max, 1.0)), 1e-6) for s, v in metric_scores.items()}

    # Temporal onset precedence in [0, 1]
    valid_onsets = [i for i in onset_indices.values() if i is not None]
    onset_prec: Dict[str, float] = {}
    if valid_onsets:
        min_o, max_o = min(valid_onsets), max(valid_onsets)
        span_o = max(5.0, float(max_o - min_o))
        for s in services:
            oi = onset_indices[s]
            onset_prec[s] = float(1.0 - (oi - min_o) / span_o) if oi is not None else 0.15
    else:
        onset_prec = {s: 0.5 for s in services}

    # 3. Log Channel: Online Drain template mining & novel error burst scoring
    log_scores: Dict[str, float] = {s: 0.0 for s in services}
    if use_logs and logs_df is not None and len(logs_df) > 0:
        t_col = "timestamp" if "timestamp" in logs_df.columns else logs_df.columns[0]
        c_col = "container_name" if "container_name" in logs_df.columns else "service_name"
        m_col = "message" if "message" in logs_df.columns else logs_df.columns[-1]
        lt = logs_df[t_col].to_numpy(dtype=np.float64)
        # Handle millisecond timestamps automatically
        if len(lt) > 0 and np.nanmedian(lt) > 1e11:
            lt = lt / 1000.0
        n_l = logs_df[(lt >= inject_time - window_before_s) & (lt < inject_time - 5.0)]
        f_l = logs_df[(lt >= inject_time) & (lt <= inject_time + window_after_s)]

        norm_map: Dict[str, List[str]] = {}
        fault_map: Dict[str, List[str]] = {}
        # Cap log lines per service for sub-second speed while preserving full fault window
        for svc_raw, grp in n_l.groupby(c_col):
            s_name = _match_service_name(str(svc_raw), services)
            if s_name:
                msgs = grp[m_col].astype(str).tolist()
                norm_map.setdefault(s_name, []).extend(msgs[-600:])
        for svc_raw, grp in f_l.groupby(c_col):
            s_name = _match_service_name(str(svc_raw), services)
            if s_name:
                msgs = grp[m_col].astype(str).tolist()
                fault_map.setdefault(s_name, []).extend(msgs[:600])

        log_res = LogAnomalyAnalyzer.score_before_after_windows(
            norm_map, fault_map, normal_duration_s=window_before_s, fault_duration_s=window_after_s
        )
        for s in services:
            log_scores[s] = float(log_res.get(s, {}).get("log_anomaly_score", 0.0))

    l_max = max(log_scores.values(), default=1.0)
    log_norm = {s: (v / max(l_max, 1.0)) if l_max > 0.5 else 0.0 for s, v in log_scores.items()}

    # 4. Trace Channel: Dynamic call-graph extraction + latency/error shift + exclusive self-time ratio
    trace_edges: Dict[Tuple[str, str], float] = {}
    trace_scores: Dict[str, float] = {s: 0.0 for s in services}
    self_time_ratios: Dict[str, float] = {s: 0.5 for s in services}

    if use_traces and traces_df is not None and len(traces_df) > 0:
        t_ms = traces_df["startTimeMillis"].to_numpy(dtype=np.float64) / 1000.0
        t_norm = traces_df[(t_ms >= inject_time - window_before_s) & (t_ms < inject_time - 5.0)]
        t_fault = traces_df[(t_ms >= inject_time) & (t_ms <= inject_time + window_after_s)]

        # Build parent->child service call graph from sampled traces (fast vectorized join!)
        sample_tr = t_fault.iloc[:15000] if len(t_fault) > 15000 else t_fault
        if len(sample_tr) > 0 and "spanID" in sample_tr.columns and "parentSpanID" in sample_tr.columns:
            span_to_svc = dict(zip(sample_tr["spanID"].astype(str), sample_tr["serviceName"].astype(str)))
            span_to_dur = dict(zip(sample_tr["spanID"].astype(str), sample_tr["duration"].to_numpy(dtype=np.float64)))
            child_dur_sum: Dict[str, float] = {}
            for sid, pid, sname, dur in zip(
                sample_tr["spanID"].astype(str),
                sample_tr["parentSpanID"].astype(str),
                sample_tr["serviceName"].astype(str),
                sample_tr["duration"].to_numpy(dtype=np.float64),
            ):
                psvc_raw = span_to_svc.get(pid)
                if psvc_raw:
                    child_dur_sum[pid] = child_dur_sum.get(pid, 0.0) + max(0.0, float(dur))
                    u = _match_service_name(psvc_raw, services)
                    v = _match_service_name(sname, services)
                    if u and v and u != v:
                        trace_edges[(u, v)] = trace_edges.get((u, v), 0.0) + 1.0

            # Compute exclusive self-time ratio per service in fault window
            svc_self: Dict[str, List[float]] = {}
            for sid, sname, dur in zip(
                sample_tr["spanID"].astype(str),
                sample_tr["serviceName"].astype(str),
                sample_tr["duration"].to_numpy(dtype=np.float64),
            ):
                u = _match_service_name(sname, services)
                if u and dur > 0:
                    c_sum = child_dur_sum.get(sid, 0.0)
                    svc_self.setdefault(u, []).append(max(0.05, min(1.0, (dur - c_sum) / dur)))
            for s, ratios in svc_self.items():
                self_time_ratios[s] = float(np.median(ratios))

        # Per-service trace latency + error-code shift between normal and fault spans
        for svc_raw, f_grp in t_fault.groupby("serviceName"):
            s = _match_service_name(str(svc_raw), services)
            if not s:
                continue
            n_grp = t_norm[t_norm["serviceName"] == svc_raw]
            dur_shift = robust_change_point_score(
                n_grp["duration"].to_numpy(dtype=np.float64) if len(n_grp) else np.array([1.0]),
                f_grp["duration"].to_numpy(dtype=np.float64),
            )
            err_boost = 0.0
            if "statusCode" in f_grp.columns:
                f_err = float((f_grp["statusCode"].fillna(0) != 0).mean())
                n_err = float((n_grp["statusCode"].fillna(0) != 0).mean()) if len(n_grp) else 0.0
                if f_err > n_err + 0.02:
                    err_boost = (f_err - n_err) * 10.0
            # Weight by self-time ratio so callers merely waiting on slow callees are discounted!
            trace_scores[s] = max(trace_scores[s], (dur_shift * (0.35 + 0.65 * self_time_ratios[s])) + err_boost)

    t_max = max(trace_scores.values(), default=1.0)
    trace_norm = {s: math.log1p(max(0.0, v)) / max(math.log1p(max(t_max, 1.0)), 1e-6) if t_max > 0.5 else 0.0 for s, v in trace_scores.items()}

    # 5. Fuse Multimodal Local Evidence + Run Causal Graph PageRank
    # Discount upstream entrypoint/frontend cascade logs when a downstream service is clearly anomalous
    entrypoint_names = {"frontend", "front-end", "frontend-external", "gateway", "teastore-webui"}
    has_downstream_metric_fault = any(
        metric_norm[s] >= 0.75 for s in services if s.lower() not in entrypoint_names
    )
    local_ev: Dict[str, float] = {}
    for s in services:
        # Upstream entrypoints log cascading HTTP timeouts/errors when callees fail;
        # discount entrypoint log weight unless the entrypoint itself dominates metrics!
        l_w = 0.35 if (s.lower() in entrypoint_names and has_downstream_metric_fault and metric_norm[s] < 0.85) else 0.75
        ev = (
            (1.00 * metric_norm[s] if use_metrics else 0.0)
            + (l_w * log_norm[s] if use_logs else 0.0)
            + (0.75 * trace_norm[s] if use_traces else 0.0)
        )
        # Amplify strong multimodal agreement (when metrics AND logs/traces both flag the same service!)
        active_mods = sum([
            metric_norm[s] >= 0.45,
            (log_norm[s] >= 0.35 and l_w >= 0.6),
            trace_norm[s] >= 0.45,
        ])
        if active_mods >= 2:
            ev *= 1.35
        local_ev[s] = ev

    if use_causal_graph and trace_edges:
        graph = build_call_graph(services, trace_edges=trace_edges, use_teastore_prior=False)
        final_scores = causal_graph_pagerank(
            graph=graph,
            local_evidence=local_ev,
            self_time_ratios=self_time_ratios,
            onset_precedence=onset_prec,
            damping=0.58,
        )
    else:
        final_scores = {s: local_ev[s] * (0.75 + 0.25 * onset_prec[s]) for s in services}

    ranked_services = sorted(services, key=lambda s: final_scores.get(s, 0.0), reverse=True)
    return {
        "ranked_services": ranked_services,
        "scores": {s: round(float(final_scores[s]), 5) for s in ranked_services},
        "metric_scores": {s: round(float(metric_scores[s]), 3) for s in ranked_services[:5]},
        "log_scores": {s: round(float(log_scores[s]), 3) for s in ranked_services[:5]},
        "trace_scores": {s: round(float(trace_scores[s]), 3) for s in ranked_services[:5]},
        "n_trace_edges": len(trace_edges),
    }


def _match_service_name(raw_name: str, known_services: Sequence[str]) -> Optional[str]:
    """Fuzzy-matches container/trace service names (e.g. `frontendservice`, `ts-auth-service`) to canonical service IDs."""
    r = raw_name.strip().lower()
    if not r:
        return None
    for s in known_services:
        if r == s.lower():
            return s
    # Strip common suffix "service" (Online Boutique traces use `frontendservice` while metrics use `frontend`)
    r_base = r[:-7] if r.endswith("service") else r
    for s in known_services:
        sl = s.lower()
        s_base = sl[:-7] if sl.endswith("service") else sl
        if r_base == s_base or r_base == sl or r == s_base:
            return s
    for s in known_services:
        if s.lower() in r or r in s.lower():
            return s
    return None
