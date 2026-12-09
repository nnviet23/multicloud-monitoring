#!/usr/bin/env python3.12
"""
Incident Fingerprint Memory & Case-Based Historical Retrieval Bank (V4).

Stores normalized multimodal incident embeddings (counterfactual metric attribution +
trace decomposition shares + distilled log semantic profile) from verified past incidents
and retrieves the Top-K most similar historical cases via cosine similarity.

Enables:
  - Case-Based Reasoning (CBR): immediately recognizing recurring failure patterns across
    clusters (e.g., matching a new MariaDB lock contention to a past DB-lock incident).
  - Novelty Alerting: flagging previously unseen failure modes when similarity < threshold.
  - Persistent audit trail (`incident_memory.json`) without modifying trained neural weights.
"""

from __future__ import annotations

import json
import os
import time
from typing import Dict, List, Optional, Sequence

import numpy as np


class IncidentMemoryBank:
    """Lightweight cosine-similarity vector store for multimodal AIOps incident fingerprints."""

    def __init__(self, path: Optional[str] = None, records: Optional[List[Dict]] = None):
        self.path = path
        self.records: List[Dict] = list(records or [])
        if path and os.path.isfile(path) and not records:
            self.load(path)

    def load(self, path: str) -> None:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.records = list(data.get("incidents", data if isinstance(data, list) else []))
        except (OSError, ValueError):
            self.records = []

    def save(self, path: Optional[str] = None) -> None:
        target = path or self.path
        if not target:
            return
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        payload = {
            "schema": "mc_aiops_incident_memory_v4",
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "count": len(self.records),
            "incidents": self.records,
        }
        with open(target, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def add_incident(
        self,
        incident_id: str,
        embedding: Sequence[float],
        root_cause_entity: str,
        fault_type: str,
        summary: str,
        causal_chain: Optional[Sequence[str]] = None,
        distilled_logs: Optional[Sequence[str]] = None,
        resolution: str = "",
        source: str = "verified_campaign",
    ) -> Dict:
        vec = np.asarray(embedding, dtype=np.float64)
        norm = float(np.linalg.norm(vec))
        unit_vec = (vec / norm).tolist() if norm > 1e-9 else vec.tolist()
        rec = {
            "incident_id": str(incident_id),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "root_cause_entity": str(root_cause_entity),
            "fault_type": str(fault_type),
            "summary": str(summary),
            "causal_chain": list(causal_chain or []),
            "distilled_logs": list(distilled_logs or [])[:3],
            "resolution": str(resolution),
            "source": str(source),
            "embedding": [round(float(x), 5) for x in unit_vec],
        }
        # Deduplicate by incident_id
        self.records = [r for r in self.records if r.get("incident_id") != incident_id]
        self.records.append(rec)
        return rec

    def retrieve_similar(
        self,
        embedding: Sequence[float],
        top_k: int = 3,
        min_similarity: float = 0.55,
        exclude_ids: Optional[Sequence[str]] = None,
    ) -> List[Dict]:
        """Returns Top-K similar past incidents ranked by cosine similarity."""
        if not self.records:
            return []
        q = np.asarray(embedding, dtype=np.float64)
        q_norm = float(np.linalg.norm(q))
        if q_norm < 1e-9:
            return []
        q = q / q_norm
        excluded = set(exclude_ids or ())

        matches = []
        for rec in self.records:
            if rec.get("incident_id") in excluded:
                continue
            v = np.asarray(rec.get("embedding", []), dtype=np.float64)
            if v.shape != q.shape:
                continue
            v_norm = float(np.linalg.norm(v))
            if v_norm < 1e-9:
                continue
            sim = float(np.dot(q, v / v_norm))
            if sim >= min_similarity:
                matches.append({
                    "incident_id": rec["incident_id"],
                    "similarity": round(sim, 4),
                    "fault_type": rec.get("fault_type", ""),
                    "root_cause_entity": rec.get("root_cause_entity", ""),
                    "summary": rec.get("summary", ""),
                    "resolution": rec.get("resolution", ""),
                })
        matches.sort(key=lambda m: m["similarity"], reverse=True)
        return matches[:top_k]

    @classmethod
    def build_default_seed(cls, path: Optional[str] = None) -> "IncidentMemoryBank":
        """Seeds the bank with canonical verified multi-cloud fault archetypes from prior campaigns."""
        from models.causal_rca import FAULT_PROTOTYPES

        bank = cls(path=path, records=[])
        seeds = [
            (
                "seed_cross_cloud_wan_delay",
                "azure:teastore-persistence",
                "CROSS_CLOUD_WAN_DELAY",
                "Cross-cloud WAN transit lag (aws<->azure > 180ms) inflating client/server P95 latency with low CPU",
                ["wan:aws->azure", "azure:teastore-persistence [ROOT_CAUSE]", "aws:teastore-webui [CASCADING_SYMPTOM]"],
                "Reset tc netem / verify inter-cluster WAN link (Runbook 01)",
            ),
            (
                "seed_mariadb_lock_contention",
                "azure:teastore-persistence",
                "DATABASE_BOTTLENECK",
                "MariaDB table/row lock contention on azure-k3d causing SQL span latency > 300ms and upstream WebUI slowdown",
                ["db:MariaDB", "azure:teastore-persistence [ROOT_CAUSE]", "aws:teastore-webui [CASCADING_SYMPTOM]"],
                "Inspect mysql processlist, kill hung lock session, verify connection pool (Runbook 07)",
            ),
            (
                "seed_jvm_memory_leak_gc_stall",
                "azure:teastore-persistence",
                "MEMORY_LEAK_GC_STALL",
                "Progressive JVM heap leak raising 2m RAM floor > 80% with stop-the-world GC pause storm",
                ["azure:teastore-persistence [ROOT_CAUSE]", "aws:teastore-webui [CASCADING_SYMPTOM]"],
                "Capture heap dump, inspect GC logs, raise memory limit or rollout restart affected deployment",
            ),
            (
                "seed_service_cpu_saturation",
                "aws:teastore-recommender",
                "SERVICE_CPU_BOTTLENECK",
                "Sustained JVM CPU saturation (>=90% core) inflating exclusive self-execution latency",
                ["aws:teastore-recommender [ROOT_CAUSE]", "aws:teastore-webui [CASCADING_SYMPTOM]"],
                "Inspect thread dump / CPU throttling and scale horizontal replicas (`kubectl scale`)",
            ),
            (
                "seed_webui_http_5xx_errors",
                "aws:teastore-webui",
                "HTTP_5XX_APPLICATION_ERROR",
                "Sustained HTTP 5xx server error burst on entrypoint service",
                ["aws:teastore-webui [ROOT_CAUSE]"],
                "Inspect distilled error templates in Loki, check recent rollout/config change, verify downstream health",
            ),
            (
                "seed_silent_log_exception_storm",
                "aws:teastore-auth",
                "SILENT_LOG_EXCEPTION_STORM",
                "Novel runtime exception burst in container logs before HTTP latency/5xx SLO breach",
                ["aws:teastore-auth [ROOT_CAUSE]"],
                "Review top distilled log template & stack trace immediately before user-visible outage occurs",
            ),
            (
                "seed_traffic_amplification_storm",
                "azure:teastore-persistence",
                "TRAFFIC_AMPLIFICATION_STORM",
                "Cross-cloud call-graph traffic conservation break: entity QPS surged >2.5x peer expectation without 5xx logs",
                ["graph_conservation:amplification", "azure:teastore-persistence [ROOT_CAUSE]"],
                "Inspect retry loops, cache bypass / N+1 queries, or rogue direct internal traffic hitting the service",
            ),
            (
                "seed_silent_traffic_blackhole",
                "aws:teastore-recommender",
                "SILENT_TRAFFIC_BLACKHOLE",
                "Cross-cloud call-graph blackhole: downstream QPS collapsed near 0 while upstream callers returned 200 OK",
                ["graph_conservation:blackhole", "aws:teastore-recommender [ROOT_CAUSE]"],
                "Inspect service discovery (teastore-registry), Kubernetes Endpoints, NetworkPolicy, and circuit-breaker state",
            ),
        ]
        for inc_id, ent, ftype, summ, chain, res in seeds:
            proto = FAULT_PROTOTYPES.get(ftype)
            if proto is not None:
                bank.add_incident(
                    incident_id=inc_id,
                    embedding=proto,
                    root_cause_entity=ent,
                    fault_type=ftype,
                    summary=summ,
                    causal_chain=chain,
                    resolution=res,
                    source="canonical_archetype",
                )
        return bank
