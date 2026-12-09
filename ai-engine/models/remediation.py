#!/usr/bin/env python3.12
"""
Grounded Runbook RAG Advisor & Structured Incident Intelligence Brief Synthesizer (V4).

Indexes the platform's real operational runbooks (`docs/runbooks/runbook-*.md`) via local
TF-IDF + structured fault-category mapping (zero external API keys required, deterministic,
sub-millisecond latency) and synthesizes a concise, evidence-grounded Incident Intelligence Brief:
  1. Executive Diagnosis (Root Cause Entity, Cloud, Fault Type, Confidence %, Conformal p-value)
  2. Causal Propagation Chain (Origin -> Root Cause -> Cascading Symptoms)
  3. Zero-Leakage Counterfactual "Why" Explanation (Observed vs Expected given current QPS & peers)
  4. Distilled Log Evidence (Top-3 Anomalous Loki Templates replacing manual log reading)
  5. Proactive Early Warning / Time-to-OOM or SLO Breach ETA
  6. Similar Historical Incidents (from IncidentMemoryBank)
  7. Grounded Runbook Steps, Diagnostic CLI Commands, and Footgun Warnings
"""

from __future__ import annotations

import glob
import math
import os
import re
from typing import Dict, List, Optional, Sequence

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Semantic query enrichment mapping each classified fault type to runbook concepts
_FAULT_QUERY_HINTS: Dict[str, str] = {
    "CROSS_CLOUD_WAN_DELAY": "spoke wan latency high cross-cloud netem inter-cluster link delay",
    "DATABASE_BOTTLENECK": "teastore database latency mysql mariadb lock slow query persistence hikari",
    "MEMORY_LEAK_GC_STALL": "memory pressure heap gc stall oom limit restart dump jvm",
    "SERVICE_CPU_BOTTLENECK": "cpu throttling saturation scale replicas pod utilization latency",
    "HTTP_5XX_APPLICATION_ERROR": "http 5xx server error rate microservice logs traces webui",
    "SILENT_LOG_EXCEPTION_STORM": "exception error logs loki trace broken application failure",
    "SUBTLE_CORRELATION_DEGRADATION": "latency degraded anomaly inference telemetry trace",
    "SERVICE_AVAILABILITY_OUTAGE": "pod unavailable deployment replicas probe unreachable outage crashloop",
    "TRAFFIC_AMPLIFICATION_STORM": "qps traffic amplification retry loop cache bypass persistence database overload",
    "SILENT_TRAFFIC_BLACKHOLE": "service discovery registry blackhole circuit breaker fallback routing endpoints",
}

# Explicit fallback mitigation playbooks when no dedicated runbook file exists for a specific fault (e.g., JVM CPU/Heap)
_FALLBACK_PLAYBOOKS: Dict[str, Dict[str, object]] = {
    "MEMORY_LEAK_GC_STALL": {
        "runbook_file": "docs/runbooks/runbook-05-otel-collector-memory-pressure.md",
        "title": "JVM Heap Memory Leak / GC Stall Mitigation",
        "mitigations": [
            "Capture JVM heap histogram before pod OOM-kills: kubectl --context k3d-{cluster} exec -n teastore deploy/{service} -- jcmd 1 GC.heap_info",
            "Inspect top distilled GC/OOM log templates and verify container memory limit headroom.",
            "Trigger graceful rolling restart if RAM floor > 85%: kubectl --context k3d-{cluster} rollout restart deployment/{service} -n teastore",
        ],
        "footguns": [
            "Do NOT abruptly delete pods before capturing heap diagnostics if this is a recurring leak.",
        ],
    },
    "SERVICE_CPU_BOTTLENECK": {
        "runbook_file": "docs/runbooks/runbook-06-ai-anomaly-inference-down.md",
        "title": "Microservice CPU Saturation Mitigation",
        "mitigations": [
            "Scale out replicas horizontally: kubectl --context k3d-{cluster} scale deployment/{service} -n teastore --replicas=2",
            "Check pod CPU throttling and thread dumps to isolate hot loops or spin-locks.",
            "Verify whether a chaos fault agent is actively attached to the container.",
        ],
        "footguns": [
            "Do NOT blame inter-cloud WAN while client-side CPU is saturated (>=85%); resolve CPU first.",
        ],
    },
    "HTTP_5XX_APPLICATION_ERROR": {
        "runbook_file": "docs/runbooks/runbook-02-cross-cluster-trace-broken.md",
        "title": "HTTP 5xx Application Error Mitigation",
        "mitigations": [
            "Inspect the Top-3 distilled Loki error templates reported below before grepping raw logs.",
            "Check pod restart / OOMKilled status: kubectl --context k3d-{cluster} get pods -n teastore -o wide",
            "Verify recent rollout history and rollback if error burst coincides with a deployment.",
        ],
        "footguns": [
            "Do NOT restart healthy downstream dependencies if errors originate inside the entrypoint.",
        ],
    },
    "SERVICE_AVAILABILITY_OUTAGE": {
        "runbook_file": "docs/runbooks/runbook-06-ai-anomaly-inference-down.md",
        "title": "Service Availability Outage / Unreachable Entrypoint Mitigation",
        "mitigations": [
            "Check deployment replicas and pod readiness: kubectl --context k3d-{cluster} get deploy,pods -n teastore -o wide",
            "Inspect recent pod events / OOMKill / CrashLoopBackOff: kubectl --context k3d-{cluster} describe deploy/{service} -n teastore",
            "Restore desired replicas immediately if scaled to zero: kubectl --context k3d-{cluster} scale deployment/{service} -n teastore --replicas=1",
        ],
        "footguns": [
            "Do NOT misdiagnose zero-traffic stale PromQL gauges as CPU or memory saturation when pods are terminated.",
        ],
    },
    "TRAFFIC_AMPLIFICATION_STORM": {
        "runbook_file": "docs/runbooks/runbook-07-teastore-database-latency.md",
        "title": "Cross-Cloud Traffic Amplification / Retry Storm Mitigation",
        "mitigations": [
            "Inspect caller fan-out and cache hit ratios for {service} (QPS diverged far above peer call-graph conservation).",
            "Check for rogue direct internal clients, retry storms, or N+1 query regressions hitting {service} on {cluster}.",
            "Verify Tempo service graph edges and rate-limit / circuit-break abusive upstream callers before saturation.",
        ],
        "footguns": [
            "Do NOT assume HTTP 200 OK and sub-500ms latency mean the service is healthy; amplification precedes cascading collapse.",
        ],
    },
    "SILENT_TRAFFIC_BLACKHOLE": {
        "runbook_file": "docs/runbooks/runbook-02-cross-cluster-trace-broken.md",
        "title": "Silent Downstream Traffic Blackhole / Service Discovery Drop Mitigation",
        "mitigations": [
            "Verify {service} is registered in Service Discovery (teastore-registry) and Kubernetes Endpoints are populated.",
            "Inspect NetworkPolicies, Ingress/Service selectors, and upstream circuit-breaker/fallback flags on {cluster}.",
            "Trigger graceful service re-registration or rolling restart: kubectl --context k3d-{cluster} rollout restart deployment/{service} -n teastore",
        ],
        "footguns": [
            "Do NOT trust green HTTP 200 entrypoint probes alone; upstream graceful degradation masks silent feature blackholes.",
        ],
    },
}


def _extract_section(markdown: str, heading_prefix: str) -> str:
    """Extracts content under a level-2 markdown heading (`## <heading_prefix>`)."""
    pat = re.compile(rf"^##\s+{re.escape(heading_prefix)}.*$", re.IGNORECASE | re.MULTILINE)
    m = pat.search(markdown)
    if not m:
        return ""
    start = m.end()
    nxt = re.search(r"^##\s+", markdown[start:], re.MULTILINE)
    return markdown[start : start + nxt.start()].strip() if nxt else markdown[start:].strip()


def _extract_numbered_steps(section_text: str, max_steps: int = 3) -> List[str]:
    steps = []
    for line in section_text.splitlines():
        s = line.strip()
        m = re.match(r"^(?:\d+\.|-)\s+\*{0,2}(.+)", s)
        if m:
            cleaned = re.sub(r"\*\*", "", m.group(1)).strip()
            if cleaned and not cleaned.startswith("```"):
                steps.append(cleaned[:220])
        if len(steps) >= max_steps:
            break
    return steps


def _extract_code_commands(section_text: str, max_cmds: int = 2) -> List[str]:
    blocks = re.findall(r"```(?:bash|sh|promql)?\n(.*?)```", section_text, re.DOTALL)
    cmds = []
    for b in blocks:
        for line in b.strip().splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                cmds.append(s[:180])
                if len(cmds) >= max_cmds:
                    return cmds
    return cmds


class RunbookRAGAdvisor:
    """Local TF-IDF + fault-aware RAG retriever over `docs/runbooks/runbook-*.md`."""

    def __init__(self, runbooks_dir: Optional[str] = None):
        if runbooks_dir is None:
            repo_root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
            runbooks_dir = os.path.join(repo_root, "docs", "runbooks")
        self.runbooks_dir = runbooks_dir
        self.docs: List[Dict[str, object]] = []
        self.vectorizer: Optional[TfidfVectorizer] = None
        self.doc_matrix = None
        self._index_runbooks()

    def _index_runbooks(self) -> None:
        if not os.path.isdir(self.runbooks_dir):
            return
        files = sorted(glob.glob(os.path.join(self.runbooks_dir, "runbook-*.md")))
        corpus = []
        for path in files:
            try:
                text = open(path, "r", encoding="utf-8").read()
            except OSError:
                continue
            title_m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
            title = title_m.group(1).strip() if title_m else os.path.basename(path)
            confirm_sec = _extract_section(text, "How to confirm")
            mit_sec = _extract_section(text, "First mitigations")
            footgun_m = re.search(r"^###\s+What NOT to do.*$", text, re.IGNORECASE | re.MULTILINE)
            footguns = []
            if footgun_m:
                sub = text[footgun_m.end():]
                nxt = re.search(r"^##\s+", sub, re.MULTILINE)
                sub = sub[: nxt.start()] if nxt else sub
                footguns = _extract_numbered_steps(sub, max_steps=2)

            rel_path = os.path.join("docs", "runbooks", os.path.basename(path))
            self.docs.append({
                "path": rel_path,
                "filename": os.path.basename(path),
                "title": title,
                "mitigations": _extract_numbered_steps(mit_sec, max_steps=3),
                "commands": _extract_code_commands(confirm_sec + "\n" + mit_sec, max_cmds=2),
                "footguns": footguns,
            })
            corpus.append(text)

        if corpus:
            self.vectorizer = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), max_features=2000)
            self.doc_matrix = self.vectorizer.fit_transform(corpus)

    def advise(
        self,
        fault_type: str,
        root_entity: str,
        causes: Optional[Sequence[str]] = None,
        distilled_logs: Optional[Sequence[Dict]] = None,
    ) -> Dict[str, object]:
        """Retrieves the best matching operational runbook + grounded remediation steps."""
        cp, _, sn = (root_entity or "aws:teastore-webui").partition(":")
        cluster = f"{cp}-k3d" if cp else "aws-k3d"
        service = sn or "teastore-webui"

        # 1. Check direct runbook mapping for core platform runbooks (WAN, DB, Inference Down)
        preferred_file = {
            "CROSS_CLOUD_WAN_DELAY": "runbook-01-spoke-wan-latency-high.md",
            "DATABASE_BOTTLENECK": "runbook-07-teastore-database-latency.md",
        }.get(fault_type)

        matched_doc = None
        retrieval_score = 0.0
        if preferred_file:
            matched_doc = next((d for d in self.docs if d["filename"] == preferred_file), None)
            if matched_doc:
                retrieval_score = 0.95

        # 2. If fault has a specialized application playbook (JVM Memory Leak / CPU / 5xx), blend with RAG
        if matched_doc is None and fault_type in _FALLBACK_PLAYBOOKS:
            pb = _FALLBACK_PLAYBOOKS[fault_type]
            return {
                "runbook_file": pb["runbook_file"],
                "title": pb["title"],
                "retrieval_score": 0.88,
                "mitigations": [m.format(cluster=cluster, service=service) for m in pb["mitigations"]],
                "commands": [],
                "footguns": list(pb["footguns"]),
            }

        # 3. General TF-IDF semantic retrieval over all indexed runbooks
        if matched_doc is None and self.vectorizer is not None and self.doc_matrix is not None:
            log_text = " ".join(str(d.get("template", "")) for d in (distilled_logs or []))
            query = " ".join([
                _FAULT_QUERY_HINTS.get(fault_type, fault_type.replace("_", " ")),
                root_entity or "",
                " ".join(causes or []),
                log_text,
            ])
            q_vec = self.vectorizer.transform([query])
            sims = cosine_similarity(q_vec, self.doc_matrix)[0]
            best_idx = int(sims.argmax())
            retrieval_score = float(sims[best_idx])
            matched_doc = self.docs[best_idx]

        if matched_doc is None:
            return {
                "runbook_file": "docs/runbooks/README.md",
                "title": "General Multi-Cloud Incident Triage",
                "retrieval_score": 0.0,
                "mitigations": [
                    f"Inspect pods and events for {service} on cluster {cluster}.",
                    "Review Grafana Golden Signals & Tempo Service Graph for cascading bottlenecks.",
                ],
                "commands": [f"kubectl --context k3d-{cluster} get pods -n teastore"],
                "footguns": [],
            }

        return {
            "runbook_file": matched_doc["path"],
            "title": matched_doc["title"],
            "retrieval_score": round(retrieval_score, 3),
            "mitigations": list(matched_doc["mitigations"]),
            "commands": list(matched_doc["commands"]),
            "footguns": list(matched_doc["footguns"]),
        }


def synthesize_incident_brief(
    rca_result: Dict[str, object],
    conformal_info: Optional[Dict[str, object]] = None,
    predictive_warnings: Optional[Sequence[Dict[str, object]]] = None,
    similar_incidents: Optional[Sequence[Dict[str, object]]] = None,
    remediation: Optional[Dict[str, object]] = None,
    trace_summary: Optional[Dict[str, object]] = None,
    expected_vs_observed: Optional[List[Dict[str, object]]] = None,
) -> Dict[str, object]:
    """Builds a structured, engineer-ready AI Incident Intelligence Brief."""
    root_ent = str(rca_result.get("root_cause_entity") or "unknown")
    fault_type = str(rca_result.get("fault_type") or "UNKNOWN_NOVEL_FAULT")
    conf_pct = float(rca_result.get("confidence_pct", 0.0))
    chain = list(rca_result.get("causal_chain") or [])
    cf_metrics = list(rca_result.get("counterfactual_metrics") or [])
    distilled_logs = list(rca_result.get("distilled_logs") or [])
    conformal_info = conformal_info or {}
    trace_summary = trace_summary or {}

    p_val = conformal_info.get("conformal_p_value")
    surprise = conformal_info.get("surprise_bits")

    # Concise one-line executive diagnosis
    chain_str = " -> ".join(chain) if chain else root_ent
    headline = f"[{fault_type}] {root_ent} (conf={conf_pct:.0f}%)"
    if p_val is not None:
        headline += f" | Conformal p={float(p_val):.4g}"
    if surprise is not None:
        headline += f" ({float(surprise):.1f} bits)"

    # Counterfactual "Why" bullets (Observed vs Workload-Conditioned Expected)
    why_bullets = []
    for item in (expected_vs_observed or [])[:3]:
        why_bullets.append(
            f"{item['feature']}: observed z={item['observed_z']:+.2f} vs workload-expected "
            f"z={item['expected_z']:+.2f} ± {item['expected_sigma']:.2f} "
            f"(counterfactual_attr={item['attribution_pct']:.0f}%)"
        )
    if not why_bullets:
        for cm in cf_metrics[:3]:
            why_bullets.append(
                f"{cm['feature']}: z={cm['z_score']:+.2f}, raw={cm['raw']} "
                f"(counterfactual_attr={cm['attribution_pct']:.0f}%)"
            )

    # Distilled log summaries (instead of dumping thousands of raw lines!)
    log_bullets = []
    for tpl in distilled_logs[:3]:
        tags_s = f" [{','.join(tpl['semantic_tags'])}]" if tpl.get("semantic_tags") else ""
        novel_s = " NEW" if tpl.get("is_novel") else ""
        log_bullets.append(
            f"({tpl.get('entity', root_ent)}) [{tpl.get('severity', 'ERROR')}{novel_s}]{tags_s} "
            f"x{tpl.get('lift_ratio', 1.0):.1f} ({tpl.get('baseline_avg_count', 0):.1f}->{tpl.get('incident_count', 0)}): "
            f"{str(tpl.get('template', ''))[:120]}"
        )

    return {
        "headline": headline,
        "root_cause_entity": root_ent,
        "fault_type": fault_type,
        "fault_confidence_pct": round(conf_pct, 1),
        "novelty_distance": rca_result.get("novelty_distance", 0.0),
        "conformal_p_value": p_val,
        "surprise_bits": surprise,
        "causal_chain": chain,
        "causal_chain_text": chain_str,
        "why_counterfactual": why_bullets,
        "distilled_log_evidence": log_bullets,
        "predictive_warnings": list(predictive_warnings or [])[:2],
        "similar_past_incidents": list(similar_incidents or [])[:2],
        "remediation": remediation or {},
        "trace_decomposition": {
            "top_wan_ms": round(float(max(trace_summary.get("wan_links", {}).values(), default=0.0)), 1),
            "self_ms": round(float(trace_summary.get("self_times", {}).get(root_ent, 0.0)), 1),
            "db_ms": round(float(trace_summary.get("db_time_ms", 0.0)), 1),
        },
    }
