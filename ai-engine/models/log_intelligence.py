#!/usr/bin/env python3.12
"""
Online Semantic Log Intelligence Engine: Streaming Drain Template Mining,
Unsupervised Log Anomaly Scoring, and Grafana Loki Integration (V4).

Scientific foundations:
  - Drain: He et al., "Drain: An Online Log Parsing Approach with Fixed Depth Tree", ICWS 2017.
  - Nezha: Yu et al., "Nezha: Interpretable Fine-Grained Root Causes Analysis for Microservices
    on Multi-modal Observability Data", ESEC/FSE 2023.
  - DeepLog / LogCluster: Unsupervised template frequency shift & unseen error template detection.

Replaces manual raw-log inspection in Grafana/Loki by:
  1. Mining structured log templates online in O(1) tree depth per log line.
  2. Learning each entity's normal template & severity baseline (incident-gated).
  3. Scoring novel error templates, error-rate bursts, template KL/JS divergence,
     and runtime semantic fault signatures (OOM, DB Lock, Timeout, 5xx, GC, Socket).
  4. Distilling thousands of raw log lines into the Top-3 Root-Cause Log Templates
     with baseline-vs-incident spike ratios and exact semantic fault tags.
"""

from __future__ import annotations

import collections
import json
import math
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

# Pre-compiled normalization patterns preserving semantic fault tokens while masking variables.
_MASK_PATTERNS: Tuple[Tuple[re.Pattern, str], ...] = (
    # ISO8601 / RFC3339 timestamps
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"), "<TS>"),
    # UUIDs
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<UUID>"),
    # Long hex IDs (traceIDs, spanIDs, pod hashes, memory addresses)
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<HEX>"),
    (re.compile(r"\b[0-9a-fA-F]{16,64}\b"), "<HEX>"),
    # IPv4 + optional port
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<IP>"),
    # URL query values (keep endpoint path for localization!)
    (re.compile(r"([?&][a-zA-Z0-9_]+)=([^&\s]+)"), r"\1=<*>"),
    # Durations / byte sizes
    (re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|us|ns|s|sec|seconds|KB|MB|GB|MiB|GiB|bytes)\b", re.IGNORECASE), "<DUR>"),
    # Generic standalone integers / floats (preserve HTTP 5xx/4xx status codes!)
    (re.compile(r"(?<!HTTP )(?<!status[=: ])(?<!code[=: ])\b\d+(?:\.\d+)?\b"), "<NUM>"),
)

_SEVERITY_FATAL = re.compile(
    r"\b(?:FATAL|CRITICAL|PANIC|OOMKILL|OUTOFMEMORYERROR|SEGFAULT)\b", re.IGNORECASE
)
_SEVERITY_HARD_ERROR = re.compile(
    r"\b(?:ERROR|SEVERE|EXCEPTION|CRASH|DEADLOCK|SQLTRANSIENTCONNECTIONEXCEPTION|NULLPOINTEREXCEPTION|500|502|503|504)\b",
    re.IGNORECASE,
)
_SEVERITY_EXPLICIT_WARN = re.compile(r"\b(?:WARN|WARNING)\b", re.IGNORECASE)
_SEVERITY_SOFT_ERROR = re.compile(
    r"\b(?:FAILED|FAILURE|TIMEOUT|REFUSED|UNAVAILABLE|TIMED OUT)\b", re.IGNORECASE
)
_SEVERITY_SOFT_WARN = re.compile(
    r"\b(?:SLOW|RETRY|THROTTL|DEGRADED|OVERLOAD|PROMOTION FAILED)\b", re.IGNORECASE
)

_SEVERITY_WEIGHTS: Dict[str, float] = {
    "FATAL": 4.0,
    "ERROR": 2.5,
    "WARN": 1.4,
    "INFO": 0.4,
}

# Semantic fault taggers (grounded in Java/TeaStore, Go/Python/Node/Online Boutique, MariaDB/MySQL)
_SEMANTIC_TAG_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("OOM_MEMORY", re.compile(r"OutOfMemoryError|Java heap space|GC overhead limit|cannot allocate memory|OOMKill|memory limit|heap exhausted", re.IGNORECASE)),
    ("GC_PRESSURE", re.compile(r"Full GC|GC pause|stop-the-world|promotion failed|ergonomics|Allocation Failure", re.IGNORECASE)),
    ("DB_ERROR_LOCK", re.compile(r"Lock wait timeout|Deadlock|SQLTransientConnectionException|SQLException|MariaDB|MySQL|HikariPool|connection pool|JDBC|database.*timeout|too many connections", re.IGNORECASE)),
    ("NETWORK_TIMEOUT", re.compile(r"SocketTimeoutException|ConnectTimeoutException|Read timed out|Connection refused|Connection reset|NoRouteToHost|deadline exceeded|context deadline|UNAVAILABLE|EOF|broken pipe|network unreachable|packet loss", re.IGNORECASE)),
    ("HTTP_5XX", re.compile(r"HTTP[/ ]1\.[01]\"\s*5\d\d|status[=: ]+5\d\d|Internal Server Error|Bad Gateway|Service Unavailable|Gateway Timeout|code[=: ]+5\d\d", re.IGNORECASE)),
    ("CODE_EXCEPTION", re.compile(r"NullPointerException|IllegalStateException|IllegalArgumentException|IndexOutOfBounds|RuntimeException|Traceback \(most recent|panic:|TypeError|KeyError|ValueError|AssertionError|Segmentation fault|Unhandled", re.IGNORECASE)),
    ("DISK_IO", re.compile(r"No space left on device|IOException|Input/output error|disk full|read-only file system|fsync", re.IGNORECASE)),
    ("AUTH_ERROR", re.compile(r"Unauthorized|Forbidden|Authentication failed|Invalid token|Access denied|401|403", re.IGNORECASE)),
)


def classify_severity(message: str) -> str:
    """Hierarchical log severity classifier respecting explicit WARN tags.

    Prevents benign database idle-connection warnings (e.g., MariaDB `[Warning] Aborted
    connection ... Got timeout reading communication packets`) from being escalated to ERROR
    while still catching unlabelled exceptions, stack traces, and hard failures.
    """
    if _SEVERITY_FATAL.search(message):
        return "FATAL"
    if _SEVERITY_HARD_ERROR.search(message):
        return "ERROR"
    if _SEVERITY_EXPLICIT_WARN.search(message):
        return "WARN"
    if _SEVERITY_SOFT_ERROR.search(message):
        return "ERROR"
    if _SEVERITY_SOFT_WARN.search(message):
        return "WARN"
    return "INFO"


def extract_semantic_tags(message: str) -> List[str]:
    return [tag for tag, pat in _SEMANTIC_TAG_PATTERNS if pat.search(message)]


def preprocess_log_message(message: str) -> List[str]:
    text = str(message or "").strip()
    if not text:
        return []
    # Truncate extremely long stack traces to head message + key exception frame
    if len(text) > 360:
        text = text[:360]
    for pat, repl in _MASK_PATTERNS:
        text = pat.sub(repl, text)
    # Tokenize on whitespace and punctuation separators while keeping dotted class names intact
    tokens = [tok for tok in re.split(r"[\s,;()\[\]{}|]+", text) if tok]
    return tokens[:32]


class _DrainCluster:
    __slots__ = ("cluster_id", "tokens", "size", "severity", "semantic_tags", "sample_message")

    def __init__(self, cluster_id: int, tokens: List[str], severity: str, tags: List[str], sample: str):
        self.cluster_id = cluster_id
        self.tokens = list(tokens)
        self.size = 1
        self.severity = severity
        self.semantic_tags = set(tags)
        self.sample_message = sample[:240]

    @property
    def template(self) -> str:
        return " ".join(self.tokens)


class StreamingDrainParser:
    """Pure-Python fixed-depth Drain online log template miner (He et al., ICWS 2017)."""

    def __init__(self, sim_threshold: float = 0.50, max_children: int = 80, max_clusters_per_leaf: int = 40):
        self.sim_threshold = float(sim_threshold)
        self.max_children = int(max_children)
        self.max_clusters_per_leaf = int(max_clusters_per_leaf)
        # Prefix tree: length -> tok0 -> tok1 -> list[_DrainCluster]
        self._tree: Dict[int, Dict[str, Dict[str, List[_DrainCluster]]]] = {}
        self.clusters: Dict[int, _DrainCluster] = {}
        self._next_id = 1

    @staticmethod
    def _token_key(tok: str) -> str:
        if tok in ("<*>", "<TS>", "<UUID>", "<HEX>", "<IP>", "<DUR>", "<NUM>"):
            return "<*>"
        if any(ch.isdigit() for ch in tok):
            return "<*>"
        return tok[:24]

    @staticmethod
    def _similarity(t1: List[str], t2: List[str]) -> Tuple[float, int]:
        n = len(t1)
        if n == 0:
            return 1.0, 0
        matches = 0
        wildcards = 0
        for a, b in zip(t1, t2):
            if a == "<*>":
                wildcards += 1
            elif a == b:
                matches += 1
        return matches / float(n), wildcards

    def parse(self, message: str) -> Dict[str, object]:
        tokens = preprocess_log_message(message)
        severity = classify_severity(message)
        tags = extract_semantic_tags(message)
        if not tokens:
            return {
                "cluster_id": 0,
                "template": "<EMPTY>",
                "severity": severity,
                "semantic_tags": tags,
                "is_new": False,
            }

        length = len(tokens)
        k1 = self._token_key(tokens[0])
        k2 = self._token_key(tokens[1]) if length > 1 else "<END>"

        len_map = self._tree.setdefault(length, {})
        if k1 not in len_map and len(len_map) >= self.max_children:
            k1 = "<*>"
        sub_map = len_map.setdefault(k1, {})
        if k2 not in sub_map and len(sub_map) >= self.max_children:
            k2 = "<*>"
        leaf = sub_map.setdefault(k2, [])

        best_cluster = None
        best_sim = -1.0
        best_wild = -1
        for cl in leaf:
            sim, wild = self._similarity(cl.tokens, tokens)
            if sim > best_sim or (sim == best_sim and wild > best_wild):
                best_sim = sim
                best_wild = wild
                best_cluster = cl

        if best_cluster is not None and best_sim >= self.sim_threshold:
            # Merge tokens into wildcards where they diverge
            for i in range(length):
                if best_cluster.tokens[i] != tokens[i]:
                    best_cluster.tokens[i] = "<*>"
            best_cluster.size += 1
            if _SEVERITY_WEIGHTS.get(severity, 0) > _SEVERITY_WEIGHTS.get(best_cluster.severity, 0):
                best_cluster.severity = severity
            best_cluster.semantic_tags.update(tags)
            return {
                "cluster_id": best_cluster.cluster_id,
                "template": best_cluster.template,
                "severity": severity,
                "semantic_tags": sorted(best_cluster.semantic_tags),
                "is_new": False,
            }

        # Create a new template cluster (cap per-leaf clusters to bound memory)
        if len(leaf) >= self.max_clusters_per_leaf and best_cluster is not None:
            best_cluster.size += 1
            best_cluster.semantic_tags.update(tags)
            return {
                "cluster_id": best_cluster.cluster_id,
                "template": best_cluster.template,
                "severity": severity,
                "semantic_tags": sorted(best_cluster.semantic_tags),
                "is_new": False,
            }

        cid = self._next_id
        self._next_id += 1
        new_cl = _DrainCluster(cid, tokens, severity, tags, str(message))
        leaf.append(new_cl)
        self.clusters[cid] = new_cl
        return {
            "cluster_id": cid,
            "template": new_cl.template,
            "severity": severity,
            "semantic_tags": sorted(new_cl.semantic_tags),
            "is_new": True,
        }


def _js_divergence(p_counts: Dict[int, float], q_counts: Dict[int, float]) -> float:
    """Jensen-Shannon divergence (base 2, in [0, 1]) between two template count distributions."""
    p_tot = float(sum(p_counts.values()))
    q_tot = float(sum(q_counts.values()))
    if p_tot <= 0 or q_tot <= 0:
        return 0.0
    keys = set(p_counts) | set(q_counts)
    js = 0.0
    for k in keys:
        p = p_counts.get(k, 0.0) / p_tot
        q = q_counts.get(k, 0.0) / q_tot
        m = 0.5 * (p + q)
        if p > 0:
            js += 0.5 * p * math.log2(p / m)
        if q > 0:
            js += 0.5 * q * math.log2(q / m)
    return float(max(0.0, min(1.0, js)))


class LogAnomalyAnalyzer:
    """Per-entity online & batch multimodal log anomaly scorer and template distiller."""

    def __init__(self, sim_threshold: float = 0.50, min_baseline_windows: int = 3):
        self.parser = StreamingDrainParser(sim_threshold=sim_threshold)
        self.min_baseline_windows = int(min_baseline_windows)
        # Per-entity baseline state (updated ONLY during verified healthy windows!)
        self.baselines: Dict[str, Dict] = {}

    def _get_baseline(self, entity_id: str) -> Dict:
        return self.baselines.setdefault(
            entity_id,
            {
                "windows": 0,
                "template_counts": collections.Counter(),
                "error_counts_hist": [],
                "warn_counts_hist": [],
                "total_lines": 0,
                "known_templates": set(),
            },
        )

    def _score_counts(
        self,
        base: Dict,
        cur_counts: Dict[int, int],
        cur_meta: Dict[int, Dict],
        n_lines: int,
        n_err: int,
        n_warn: int,
        cur_tags: collections.Counter,
    ) -> Dict[str, object]:
        base_windows = max(1, int(base["windows"]))
        base_tcounts = base["template_counts"]
        known = base["known_templates"]

        # 1. Novel template detection (weighted by severity: novel ERROR/FATAL >> novel INFO)
        novel_err_lines = 0
        novel_info_lines = 0
        for cid, cnt in cur_counts.items():
            if cid not in known:
                sev = cur_meta[cid]["severity"]
                if sev in ("FATAL", "ERROR"):
                    novel_err_lines += cnt
                elif sev == "WARN":
                    novel_err_lines += 0.5 * cnt
                else:
                    novel_info_lines += cnt
        novel_score = math.log1p(novel_err_lines) * 1.35 + (
            0.25 * math.log1p(novel_info_lines) if base["windows"] >= self.min_baseline_windows else 0.0
        )

        # 2. Error & Warn burst robust z-score against baseline windows
        err_hist = base["error_counts_hist"]
        if len(err_hist) >= self.min_baseline_windows:
            err_med = float(np.median(err_hist))
            err_iqr = float(np.percentile(err_hist, 75) - np.percentile(err_hist, 25))
            err_scale = max(err_iqr, float(np.std(err_hist)), 1.0)
            error_burst_z = max(0.0, (n_err - err_med) / err_scale)
        else:
            # Cold-start: explicit ERROR/FATAL lines still surface cleanly
            error_burst_z = math.log1p(n_err) * 0.9 if n_err > 0 else 0.0

        warn_hist = base["warn_counts_hist"]
        if len(warn_hist) >= self.min_baseline_windows:
            w_med = float(np.median(warn_hist))
            w_scale = max(float(np.std(warn_hist)), 2.0)
            warn_burst_z = max(0.0, (n_warn - w_med) / w_scale)
        else:
            warn_burst_z = 0.0

        # 3. Template distribution shift (Jensen-Shannon divergence)
        js_div = _js_divergence(cur_counts, base_tcounts) if base["total_lines"] > 0 else 0.0

        # 4. Semantic fault tag boost (OOM, DB lock, Timeout, 5xx, Exception)
        tag_boost = 0.0
        for tag, cnt in cur_tags.items():
            w = 1.6 if tag in ("OOM_MEMORY", "DB_ERROR_LOCK", "CODE_EXCEPTION") else 1.1
            # Compare against baseline occurrence of templates carrying this tag
            base_tag_rate = sum(
                c for cid, c in base_tcounts.items()
                if cid in self.parser.clusters and tag in self.parser.clusters[cid].semantic_tags
            ) / float(base_windows)
            if cnt > max(1.0, base_tag_rate * 2.0):
                tag_boost += w * math.log1p(cnt - base_tag_rate)

        # Composite bounded log anomaly score
        log_score = (
            0.40 * min(8.0, error_burst_z)
            + 0.35 * min(8.0, novel_score)
            + 0.15 * (js_div * 5.0)
            + 0.10 * min(5.0, warn_burst_z)
            + 0.25 * min(6.0, tag_boost)
        )

        # 5. Distill Top-3 Root-Cause Anomalous Templates (replacing manual raw log reading!)
        distilled = []
        for cid, cnt in cur_counts.items():
            meta = cur_meta[cid]
            sev = meta["severity"]
            sev_w = _SEVERITY_WEIGHTS.get(sev, 0.4)
            base_rate = base_tcounts.get(cid, 0.0) / float(base_windows)
            lift = (cnt + 0.5) / (base_rate + 0.5)
            is_novel = cid not in known
            tags = meta["semantic_tags"]
            # Only surface templates that spiked meaningfully, are novel errors/warns, or carry fault tags
            if (sev in ("FATAL", "ERROR") and (lift >= 1.8 or is_novel)) or (
                tags and lift >= 1.5
            ) or (sev == "WARN" and lift >= 3.0):
                rank_score = math.log1p(cnt) * math.log1p(lift) * sev_w * (1.5 if is_novel else 1.0) * (1.3 if tags else 1.0)
                distilled.append({
                    "template_id": cid,
                    "template": meta["template"],
                    "severity": sev,
                    "semantic_tags": tags,
                    "incident_count": int(cnt),
                    "baseline_avg_count": round(base_rate, 2),
                    "lift_ratio": round(lift, 2),
                    "is_novel": bool(is_novel),
                    "sample": meta["sample"],
                    "rank_score": round(rank_score, 3),
                })
        distilled.sort(key=lambda d: d["rank_score"], reverse=True)

        return {
            "log_anomaly_score": round(float(log_score), 4),
            "log_lines": int(n_lines),
            "error_lines": int(n_err),
            "warn_lines": int(n_warn),
            "error_burst_z": round(float(error_burst_z), 3),
            "novel_error_score": round(float(novel_score), 3),
            "template_js_div": round(float(js_div), 4),
            "semantic_tags": dict(cur_tags.most_common(5)),
            "distilled_templates": distilled[:3],
            "baseline_windows": int(base["windows"]),
        }

    def observe_window(
        self,
        entity_id: str,
        messages: Sequence[str],
        learn_baseline: bool = True,
    ) -> Dict[str, object]:
        """Parses and scores one cycle's log messages for `entity_id`.

        `learn_baseline=True` should ONLY be passed when the cluster/entity is verified healthy,
        so fault logs NEVER contaminate the normal template distribution!
        """
        base = self._get_baseline(entity_id)
        cur_counts: Dict[int, int] = collections.Counter()
        cur_meta: Dict[int, Dict] = {}
        cur_tags: collections.Counter = collections.Counter()
        n_err = 0
        n_warn = 0

        for msg in messages:
            parsed = self.parser.parse(msg)
            cid = int(parsed["cluster_id"])
            if cid == 0:
                continue
            cur_counts[cid] += 1
            sev = str(parsed["severity"])
            if sev in ("FATAL", "ERROR"):
                n_err += 1
            elif sev == "WARN":
                n_warn += 1
            for tg in parsed["semantic_tags"]:
                cur_tags[tg] += 1
            if cid not in cur_meta:
                cur_meta[cid] = {
                    "template": parsed["template"],
                    "severity": sev,
                    "semantic_tags": list(parsed["semantic_tags"]),
                    "sample": str(msg)[:220],
                }

        result = self._score_counts(base, cur_counts, cur_meta, len(messages), n_err, n_warn, cur_tags)

        # Update baseline AFTER scoring, strictly gated against self-poisoning:
        # never absorb an anomalous error burst into the healthy log template baseline!
        is_log_suspicious = (
            result["log_anomaly_score"] >= 1.8
            or (base["windows"] >= 2 and n_err >= 2 and result["error_burst_z"] >= 2.0)
        )
        if learn_baseline and len(messages) > 0 and not is_log_suspicious:
            base["windows"] += 1
            base["total_lines"] += len(messages)
            base["template_counts"].update(cur_counts)
            base["known_templates"].update(cur_counts.keys())
            base["error_counts_hist"].append(n_err)
            base["warn_counts_hist"].append(n_warn)
            if len(base["error_counts_hist"]) > 120:
                base["error_counts_hist"].pop(0)
                base["warn_counts_hist"].pop(0)

        return result

    @classmethod
    def score_before_after_windows(
        cls,
        normal_logs_by_service: Dict[str, Sequence[str]],
        fault_logs_by_service: Dict[str, Sequence[str]],
        normal_duration_s: float = 60.0,
        fault_duration_s: float = 60.0,
        window_step_s: float = 20.0,
    ) -> Dict[str, Dict[str, object]]:
        """Batch evaluator for offline multimodal benchmarks (e.g., RCAEval RE2/RE3).

        Splits normal logs into baseline sub-windows, fits Drain templates strictly on the
        pre-injection normal logs, and scores the post-injection fault logs per service.
        """
        analyzer = cls(min_baseline_windows=2)
        all_svcs = sorted(set(normal_logs_by_service) | set(fault_logs_by_service))
        n_norm_chunks = max(2, int(round(max(normal_duration_s, window_step_s) / max(window_step_s, 1.0))))
        scale_ratio = max(1.0, fault_duration_s / max(window_step_s, 1.0))

        # 1. Fit baseline strictly on normal logs
        for svc in all_svcs:
            n_msgs = list(normal_logs_by_service.get(svc, ()))
            if not n_msgs:
                continue
            chunk_sz = max(1, len(n_msgs) // n_norm_chunks)
            for start in range(0, len(n_msgs), chunk_sz):
                chunk = n_msgs[start : start + chunk_sz]
                if chunk:
                    analyzer.observe_window(svc, chunk, learn_baseline=True)

        # 2. Score fault window normalized to comparable window duration
        results: Dict[str, Dict[str, object]] = {}
        for svc in all_svcs:
            f_msgs = list(fault_logs_by_service.get(svc, ()))
            if not f_msgs:
                results[svc] = {
                    "log_anomaly_score": 0.0,
                    "log_lines": 0,
                    "error_lines": 0,
                    "warn_lines": 0,
                    "error_burst_z": 0.0,
                    "novel_error_score": 0.0,
                    "template_js_div": 0.0,
                    "semantic_tags": {},
                    "distilled_templates": [],
                }
                continue
            # Sub-chunk fault logs into window_step_s slices and take peak anomaly window
            n_f_chunks = max(1, int(round(scale_ratio)))
            chunk_sz = max(1, len(f_msgs) // n_f_chunks)
            best_res = None
            for start in range(0, len(f_msgs), chunk_sz):
                chunk = f_msgs[start : start + chunk_sz]
                if not chunk:
                    continue
                res = analyzer.observe_window(svc, chunk, learn_baseline=False)
                if best_res is None or res["log_anomaly_score"] > best_res["log_anomaly_score"]:
                    best_res = res
            results[svc] = best_res
        return results


class LokiLogClient:
    """Real-time Grafana Loki HTTP API client for Multi-Cloud TeaStore container logs.

    Queries `/loki/api/v1/query_range` with strict wall-clock timeouts so the AI detector
    remains fast (<30ms when Loki is warm) and degrades gracefully if Loki is unreachable.
    """

    def __init__(self, base_url: str = "http://localhost:3100", auto_port_forward: bool = True):
        env_url = os.environ.get("LOKI_URL")
        self.base_url = (env_url or base_url or "http://localhost:3100").rstrip("/")
        self.pf_proc = None
        self.available = False
        self._ensure_connection(auto_port_forward=auto_port_forward)

    def _ensure_connection(self, auto_port_forward: bool = True):
        if self._ping():
            self.available = True
            print(f"[Loki] Connected directly to {self.base_url}", flush=True)
            return
        if not auto_port_forward or self.base_url not in ("http://localhost:3100", "http://127.0.0.1:3100"):
            print(f"[Loki] Endpoint unavailable: {self.base_url} (continuing with degraded log signal)", flush=True)
            return
        print(f"[Loki] {self.base_url} not reachable. Attempting kubectl port-forward...", flush=True)
        try:
            cmd = [
                "kubectl", "--context", "k3d-hub-k3d", "-n", "monitoring",
                "port-forward", "svc/loki", "3100:3100",
            ]
            self.pf_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(2.0)
            if self._ping():
                self.available = True
                print(f"[Loki] Port-forward active (PID: {self.pf_proc.pid})", flush=True)
            else:
                print("[Loki] Port-forward did not become ready; continuing gracefully.", flush=True)
        except Exception as err:
            print(f"[Loki] Port-forward unavailable: {err}", flush=True)

    def _ping(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/ready")
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    @staticmethod
    def _extract_entity_id(labels: Dict[str, str], resources: Optional[Dict[str, object]] = None) -> Optional[str]:
        """Maps Loki OTLP / Kubernetes stream labels & OTLP JSON resources to `cloud_provider:service_name`."""
        res = resources or {}
        cp = str(
            res.get("cloud.provider")
            or res.get("cloud_provider")
            or labels.get("cloud_provider")
            or labels.get("cloud.provider")
            or str(res.get("k8s.cluster.name") or labels.get("k8s_cluster_name") or "").replace("-k3d", "")
            or ""
        ).strip()
        sn = str(
            res.get("service.name")
            or res.get("service_name")
            or labels.get("service_name")
            or labels.get("service.name")
            or labels.get("job")
            or labels.get("app")
            or labels.get("k8s_container_name")
            or labels.get("container")
            or ""
        ).strip()
        if not sn:
            return None
        if sn in ("webui", "auth", "image", "recommender", "registry", "persistence", "db"):
            sn = f"teastore-{sn}"
        if not cp:
            cp = "azure" if ("persistence" in sn or "db" in sn or "mysql" in sn or "mariadb" in sn) else "aws"
        return f"{cp}:{sn}"

    @staticmethod
    def _unwrap_otlp_log(raw_line: str) -> Tuple[str, Optional[Dict[str, object]]]:
        """Unwraps Loki OTLP JSON envelope `{"body": "...", "resources": {...}}` when present."""
        text = str(raw_line or "")
        if text.startswith("{") and '"body"' in text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict) and "body" in parsed:
                    body = str(parsed.get("body", "")).strip()
                    resources = parsed.get("resources") if isinstance(parsed.get("resources"), dict) else None
                    return body, resources
            except ValueError:
                pass
        return text, None

    def fetch_recent_logs(
        self,
        lookback_seconds: int = 30,
        limit: int = 400,
        timeout: float = 2.5,
        query: Optional[str] = None,
    ) -> Dict[str, object]:
        """Queries Loki for recent TeaStore / spoke OTLP logs grouped by entity ID."""
        out: Dict[str, object] = {
            "loki_ok": True,
            "loki_errors": [],
            "logs_by_entity": {},
            "total_lines": 0,
        }
        now_ns = int(time.time() * 1e9)
        start_ns = now_ns - int(lookback_seconds * 1e9)

        # Match live OTLP exporter schema (`exporter="OTLP"`, `job="teastore-*"`) first!
        candidate_queries = [query] if query else [
            '{exporter="OTLP", job=~"teastore-.*|mariadb|mysql"}',
            '{exporter="OTLP"}',
            '{service_name=~"teastore-.*|mariadb|mysql"}',
            '{k8s_namespace_name="teastore"}',
        ]

        payload = None
        last_err = None
        for q in candidate_queries:
            params = urllib.parse.urlencode({
                "query": q,
                "start": str(start_ns),
                "end": str(now_ns),
                "limit": str(limit),
                "direction": "backward",
            })
            url = f"{self.base_url}/loki/api/v1/query_range?{params}"
            try:
                req = urllib.request.Request(url)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if data.get("status") == "success":
                    streams = data.get("data", {}).get("result", [])
                    if streams:
                        payload = streams
                        self.available = True
                        break
                    payload = []
                    self.available = True
            except Exception as err:
                last_err = f"{type(err).__name__}: {err}"
                continue

        if payload is None:
            out["loki_ok"] = False
            if last_err:
                out["loki_errors"].append(last_err)
            return out

        logs_by_entity: Dict[str, List[str]] = {}
        total = 0
        for stream in payload:
            labels = stream.get("stream", {})
            vals = stream.get("values", [])
            for entry in vals:
                if len(entry) < 2:
                    continue
                body, resources = self._unwrap_otlp_log(entry[1])
                if not body:
                    continue
                eid = self._extract_entity_id(labels, resources)
                if not eid:
                    continue
                logs_by_entity.setdefault(eid, []).append(body)
                # Mirror MariaDB / teastore-db server logs onto azure:teastore-persistence
                # so database-tier lock/connection warnings enrich the data-tier entity!
                if eid.endswith(":teastore-db") or eid.endswith(":mariadb"):
                    cp = eid.split(":", 1)[0]
                    logs_by_entity.setdefault(f"{cp}:teastore-persistence", []).append(f"[DB] {body}")
                total += 1

        out["logs_by_entity"] = logs_by_entity
        out["total_lines"] = total
        return out

    def close(self):
        if self.pf_proc:
            try:
                self.pf_proc.terminate()
                self.pf_proc.wait(timeout=3)
            except Exception:
                pass
