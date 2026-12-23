#!/usr/bin/env python3
"""
OTel Collector Configuration Validator & OTelBin Exporter
Validates OpenTelemetry Collector configurations against architectural rules (ADR-0007)
and exports unified YAML definitions for visualization on https://www.otelbin.io/
"""

import argparse
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = REPO_ROOT / "docs" / "diagrams" / "generated"

HUB_CONFIG_PATH = REPO_ROOT / "deploy" / "platform" / "telemetry" / "otel-collector" / "gateway" / "03-configmap.yaml"
SPOKE_CONFIG_PATH = REPO_ROOT / "deploy" / "platform" / "telemetry" / "otel-collector" / "edge" / "02-configmap.yaml"

def extract_otel_yaml_from_configmap(configmap_path: Path, config_key: str = "collector-config.yaml") -> dict:
    if not configmap_path.exists():
        raise FileNotFoundError(f"ConfigMap file not found: {configmap_path}")
    
    with open(configmap_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    
    raw_cfg = data.get("data", {}).get(config_key, "")
    if not raw_cfg:
        # Fallback to scanning data values
        for v in data.get("data", {}).values():
            if "receivers:" in v and "service:" in v:
                raw_cfg = v
                break
    
    if not raw_cfg:
        raise ValueError(f"No collector config found inside {configmap_path}")
    
    return yaml.safe_load(raw_cfg)

def validate_spoke_architecture(cfg: dict) -> list[str]:
    violations = []
    connectors = cfg.get("connectors", {})
    processors = cfg.get("processors", {})
    exporters = cfg.get("exporters", {})
    service_pipelines = cfg.get("service", {}).get("pipelines", {})

    # ADR §4.2: Metrics-before-Sampling — tail_sampling MUST NOT run at Spoke Edge
    if "tail_sampling" in processors:
        violations.append("[Spoke Violation] 'tail_sampling' must run on Hub Gateway, not Spoke Edge (ADR §4.2).")
    if "spanmetrics" not in connectors:
        violations.append("[Spoke Violation] 'spanmetrics' connector missing on Spoke Edge (100% valid spans).")
    if "redaction" not in processors:
        violations.append("[Spoke Violation] 'redaction' PII processor missing on Spoke Edge.")

    # Verify filter/drop_noise covers both url.path and http.target
    drop_spans = processors.get("filter/drop_noise", {}).get("traces", {}).get("span", [])
    drop_blob = "\n".join(drop_spans)
    for attr in ('attributes["url.path"]', 'attributes["http.target"]'):
        if attr not in drop_blob:
            violations.append(f"[Spoke Violation] 'filter/drop_noise' missing span filter for {attr}.")

    otlp_hub = exporters.get("otlp/hub", {})
    if otlp_hub.get("compression") != "gzip":
        violations.append("[Spoke Violation] 'otlp/hub' exporter must enable gzip compression.")
    if otlp_hub.get("tls", {}).get("min_version") != "1.3":
        violations.append("[Spoke Violation] 'otlp/hub' exporter must enforce TLS 1.3.")

    traces_pipe = service_pipelines.get("traces", {})
    if "spanmetrics" not in traces_pipe.get("exporters", []):
        violations.append("[Spoke Violation] 'traces' pipeline must export 100% valid spans to 'spanmetrics'.")
    if "redaction" not in traces_pipe.get("processors", []):
        violations.append("[Spoke Violation] 'traces' pipeline must include 'redaction' processor.")

    metrics_pipe = service_pipelines.get("metrics", {})
    if "spanmetrics" not in metrics_pipe.get("receivers", []):
        violations.append("[Spoke Violation] 'metrics' pipeline must receive from 'spanmetrics' connector.")

    logs_pipe = service_pipelines.get("logs", {})
    if "redaction" not in logs_pipe.get("processors", []):
        violations.append("[Spoke Violation] 'logs' pipeline must include 'redaction' processor.")

    for pipe_name, pipe_data in service_pipelines.items():
        pipe_processors = pipe_data.get("processors", [])
        if "tail_sampling" in pipe_processors:
            violations.append(f"[Spoke Violation] Pipeline '{pipe_name}' must not contain 'tail_sampling'.")
        if pipe_processors and pipe_processors[0] != "memory_limiter":
            violations.append(
                f"[Spoke Violation] Pipeline '{pipe_name}' does not start with 'memory_limiter' (found: {pipe_processors[0]})."
            )
        if len(pipe_processors) < 2 or pipe_processors[1] != "resourcedetection":
            violations.append(
                f"[Spoke Violation] Pipeline '{pipe_name}' must place 'resourcedetection' immediately after 'memory_limiter'."
            )
        if pipe_name.startswith("metrics"):
            for pname in pipe_processors:
                if pname.startswith("attributes"):
                    actions = processors.get(pname, {}).get("actions", [])
                    if any(isinstance(a, dict) and a.get("action") == "delete" for a in actions):
                        violations.append(
                            f"[Spoke Violation] Metric pipeline '{pipe_name}' uses '{pname}' with action=delete; use metricstransform instead."
                        )

    return violations


def validate_hub_architecture(cfg: dict) -> list[str]:
    violations = []
    receivers = cfg.get("receivers", {})
    connectors = cfg.get("connectors", {})
    processors = cfg.get("processors", {})
    exporters = cfg.get("exporters", {})
    service_pipelines = cfg.get("service", {}).get("pipelines", {})

    # ADR §4.2: servicegraph on 100% spans, tail_sampling (>=500ms) on Hub, no spanmetrics on Hub
    if "spanmetrics" in connectors:
        violations.append("[Hub Violation] 'spanmetrics' belongs on Spoke Edge (100% traffic), not Hub Gateway.")
    if "servicegraph" not in connectors:
        violations.append("[Hub Violation] 'servicegraph' connector missing on Hub Gateway.")
    if "redaction" not in processors:
        violations.append("[Hub Violation] 'redaction' PII processor missing on Hub Gateway.")

    # mTLS 1.3 with client CA enforced on both :4317 and :4318
    otlp_protocols = receivers.get("otlp", {}).get("protocols", {})
    for proto in ("grpc", "http"):
        tls = otlp_protocols.get(proto, {}).get("tls", {})
        if tls.get("min_version") != "1.3" or not tls.get("client_ca_file"):
            violations.append(f"[Hub Violation] OTLP {proto} receiver must enforce mTLS 1.3 with client_ca_file.")

    # tail_sampling policy checks (100% ERROR, 100% >= 500ms, 20% normal, 5s, 2000)
    ts_cfg = processors.get("tail_sampling")
    if not isinstance(ts_cfg, dict):
        violations.append("[Hub Violation] 'tail_sampling' processor missing on Hub Gateway.")
    else:
        if ts_cfg.get("decision_wait") != "5s" or int(ts_cfg.get("num_traces", 0)) != 2000:
            violations.append("[Hub Violation] 'tail_sampling' must set decision_wait=5s and num_traces=2000.")
        policies = ts_cfg.get("policies", [])
        has_error = any(
            p.get("type") == "status_code" and "ERROR" in p.get("status_code", {}).get("status_codes", [])
            for p in policies if isinstance(p, dict)
        )
        has_latency = any(
            p.get("type") == "latency" and float(p.get("latency", {}).get("threshold_ms", 0)) == 500.0
            for p in policies if isinstance(p, dict)
        )
        has_prob = any(
            p.get("type") == "probabilistic" and float(p.get("probabilistic", {}).get("sampling_percentage", 0)) == 20.0
            for p in policies if isinstance(p, dict)
        )
        if not has_error:
            violations.append("[Hub Violation] 'tail_sampling' missing status_code ERROR policy.")
        if not has_latency:
            violations.append("[Hub Violation] 'tail_sampling' must set latency threshold_ms=500 (ADR §4.2).")
        if not has_prob:
            violations.append("[Hub Violation] 'tail_sampling' missing probabilistic policy sampling_percentage=20.")

    # traces pipeline feeds 100% spans to servicegraph before tail_sampling in traces/storage
    traces_pipe = service_pipelines.get("traces", {})
    if "tail_sampling" in traces_pipe.get("processors", []):
        violations.append("[Hub Violation] 'traces' pipeline must not run 'tail_sampling' before 'servicegraph'.")
    if "servicegraph" not in traces_pipe.get("exporters", []):
        violations.append("[Hub Violation] 'traces' pipeline must export to 'servicegraph'.")

    storage_pipe = service_pipelines.get("traces/storage", {})
    if "tail_sampling" not in storage_pipe.get("processors", []):
        violations.append("[Hub Violation] 'traces/storage' pipeline must apply 'tail_sampling'.")

    # S3 raw & normalized must enable gzip compression
    for exp_name in ("awss3/raw", "awss3/normalized"):
        if exporters.get(exp_name, {}).get("s3uploader", {}).get("compression") != "gzip":
            violations.append(f"[Hub Violation] Exporter '{exp_name}' must enable s3uploader.compression=gzip.")

    # Metrics pushed to Prometheus OTLP endpoint (/api/v1/otlp)
    prom_otlp = exporters.get("otlphttp/prometheus", {})
    if not str(prom_otlp.get("endpoint", "")).endswith("/api/v1/otlp"):
        violations.append("[Hub Violation] Exporter 'otlphttp/prometheus' must target Prometheus '/api/v1/otlp'.")
    if "otlphttp/prometheus" not in service_pipelines.get("metrics", {}).get("exporters", []):
        violations.append("[Hub Violation] 'metrics' pipeline must export to 'otlphttp/prometheus'.")

    for pipe_name, pipe_data in service_pipelines.items():
        pipe_processors = pipe_data.get("processors", [])
        if pipe_processors and pipe_processors[0] != "memory_limiter":
            violations.append(
                f"[Hub Violation] Pipeline '{pipe_name}' does not start with 'memory_limiter' (found: {pipe_processors[0]})."
            )
        if pipe_name.startswith("metrics"):
            for pname in pipe_processors:
                if pname.startswith("attributes"):
                    actions = processors.get(pname, {}).get("actions", [])
                    if any(isinstance(a, dict) and a.get("action") == "delete" for a in actions):
                        violations.append(
                            f"[Hub Violation] Metric pipeline '{pipe_name}' uses '{pname}' with action=delete; use metricstransform instead."
                        )

    # BLOCKER-1 regression guard: simulated cloud-metadata set() in transform/normalize_cloud must not overwrite IMDS
    norm = processors.get("transform/normalize_cloud", {})
    guarded_keys = (
        "cloud.provider", "cloud.region", "cloud.account.id", "microsoft.entra.tenant_id",
        "cloud.platform", "network.vpc.id", "network.vnet.id", "network.subnet.id",
        "network.security_group.id", "cloud.identity.arn", "cloud.resource_id",
        "deployment.environment.name",
    )
    for section in ("log_statements", "trace_statements", "metric_statements"):
        for block in norm.get(section) or []:
            if block.get("context") != "resource":
                continue
            for stmt in block.get("statements") or []:
                for key in guarded_keys:
                    if stmt.startswith(f'set(attributes["{key}"],') and " == nil" not in stmt:
                        violations.append(
                            f"[Hub Violation] Unconditional overwrite in transform/normalize_cloud.{section}: {stmt}"
                        )

    return violations

def main():
    parser = argparse.ArgumentParser(description="Validate OpenTelemetry Collector configurations")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate rules only without writing docs/diagrams/generated/*.yaml",
    )
    args = parser.parse_args()

    print("=" * 70)
    print(" OpenTelemetry Architecture Rule Validator & OTelBin Exporter")
    print("=" * 70)

    if not args.check:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    errors = []

    # 1. Validate & Export Spoke
    try:
        spoke_cfg = extract_otel_yaml_from_configmap(SPOKE_CONFIG_PATH)
        spoke_errs = validate_spoke_architecture(spoke_cfg)
        errors.extend(spoke_errs)

        if not args.check:
            spoke_merged_file = OUTPUT_DIR / "spoke-otel-merged.yaml"
            with open(spoke_merged_file, "w", encoding="utf-8") as f:
                yaml.dump(spoke_cfg, f, default_flow_style=False, sort_keys=False)
            print(f"[OK] Exported Spoke Collector config -> {spoke_merged_file}")
    except (OSError, ValueError, yaml.YAMLError) as e:
        errors.append(f"[Spoke Error] {e!s}")

    # 2. Validate & Export Hub
    try:
        hub_cfg = extract_otel_yaml_from_configmap(HUB_CONFIG_PATH)
        hub_errs = validate_hub_architecture(hub_cfg)
        errors.extend(hub_errs)

        if not args.check:
            hub_merged_file = OUTPUT_DIR / "hub-otel-merged.yaml"
            with open(hub_merged_file, "w", encoding="utf-8") as f:
                yaml.dump(hub_cfg, f, default_flow_style=False, sort_keys=False)
            print(f"[OK] Exported Hub Collector config   -> {hub_merged_file}")
    except (OSError, ValueError, yaml.YAMLError) as e:
        errors.append(f"[Hub Error] {e!s}")

    print("-" * 70)
    if errors:
        print("❌ ARCHITECTURAL VALIDATION FAILED:")
        for err in errors:
            print(f"  - {err}")
        print("\nPlease fix the above architectural violations before deploying!")
        sys.exit(1)
    else:
        print("✅ ALL ARCHITECTURAL RULES PASSED (ADR-0007):")
        print("  - Spoke Edge: Pre-filtering active, 100% spans -> spanmetrics (no trace sampling on Edge), memory_limiter leading.")
        print("  - Hub Gateway: traces/servicegraph processes 100% traces before tail_sampling (ERROR, >=500ms, 20% probabilistic).")
        print("  - Pipeline Hygiene: memory_limiter placed first in all pipelines.")
        print("\n💡 Direct OTelBin Visual Inspection:")
        print("  Open https://www.otelbin.io/ in your browser and paste:")
        print(f"    - Hub:   {OUTPUT_DIR / 'hub-otel-merged.yaml'}")
        print(f"    - Spoke: {OUTPUT_DIR / 'spoke-otel-merged.yaml'}")
        print("=" * 70)

if __name__ == "__main__":
    main()
