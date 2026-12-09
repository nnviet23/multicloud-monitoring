"""Consolidated domain validation tests for Observability, Telemetry, Dashboards, Rules, SLOs & Alerting."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARDS_DIR = REPO_ROOT / "deploy" / "platform" / "observability" / "grafana" / "dashboards"
RULES_DIR = REPO_ROOT / "deploy" / "platform" / "observability" / "prometheus" / "rules"
OTEL_EDGE_DIR = REPO_ROOT / "deploy" / "platform" / "telemetry" / "otel-collector" / "edge"
OTEL_GW_DIR = REPO_ROOT / "deploy" / "platform" / "telemetry" / "otel-collector" / "gateway"

EXPECTED_DASHBOARDS = [
    "01-overview.json",
    "02-topology.json",
    "03-slos.json",
    "04-slo-detail.json",
    "05-metrics.json",
    "06-events.json",
    "07-network.json",
    "08-database.json",
]

EXPECTED_RULE_FILES = [
    "01-host-rules.yaml",
    "02-kubernetes-rules.yaml",
    "03-mysql-rules.yaml",
    "04-jvm-rules.yaml",
    "05-wan-network-rules.yaml",
    "06-thanos-rules.yaml",
    "07-cert-manager-rules.yaml",
    "08-opentelemetry-collector-rules.yaml",
]


def test_exactly_eight_standardized_dashboards_exist_and_normalized() -> None:
    """Verify 8 standardized dashboards exist, are valid JSON with panels, locked UIDs, and no legacy datasource UIDs."""
    assert DASHBOARDS_DIR.is_dir()
    actual_files = sorted(f.name for f in DASHBOARDS_DIR.glob("*.json"))
    assert actual_files == sorted(EXPECTED_DASHBOARDS)

    expected_uids = {"04-slo-detail.json": "slo-detail", "06-events.json": "06-events"}
    for fname in EXPECTED_DASHBOARDS:
        raw = (DASHBOARDS_DIR / fname).read_text(encoding="utf-8")
        data = json.loads(raw)
        assert isinstance(data, dict) and data.get("title"), f"{fname} missing title"
        if fname in expected_uids:
            assert data.get("uid") == expected_uids[fname]
        panels = data.get("panels", [])
        total_panels = len(panels) + sum(len(p.get("panels", [])) for p in panels if p.get("type") == "row")
        assert total_panels > 0, f"{fname} has no panels"
        assert "__inputs" not in data, f"{fname} contains __inputs"
        for legacy in ("${DS_PROMETHEUS}", "${ds_prometheus}", "thanos-query-ds", "loki-ds", "tempo-ds", "ccssRIenz", 'exporter=\\"OTLP\\"'):
            assert legacy not in raw, f"{fname} contains legacy token {legacy}"

    for ds_dash in ("05-metrics.json", "08-database.json"):
        assert "${datasource}" in (DASHBOARDS_DIR / ds_dash).read_text(encoding="utf-8")


def test_dashboard_kustomization_splits_eight_configmaps_and_overview_panels() -> None:
    """Verify dashboards/kustomization.yaml defines 8 configMapGenerators and 01-overview excludes removed AI panel."""
    kust = yaml.safe_load((DASHBOARDS_DIR / "kustomization.yaml").read_text(encoding="utf-8"))
    gen_opts = kust.get("generatorOptions", {})
    assert gen_opts.get("labels", {}).get("grafana_dashboard") == "1"
    assert gen_opts.get("annotations", {}).get("grafana_folder") == "Multi-Cloud Observability"
    assert "commonAnnotations" not in kust

    cm_gens = kust.get("configMapGenerator", [])
    assert len(cm_gens) == 8
    referenced = [f for cm in cm_gens for f in cm.get("files", [])]
    assert sorted(referenced) == sorted(EXPECTED_DASHBOARDS)

    overview_raw = (DASHBOARDS_DIR / "01-overview.json").read_text(encoding="utf-8")
    assert "ai_anomaly_likelihood_percent" not in overview_raw
    assert "ai_reconstruction_error" not in overview_raw
    overview = json.loads(overview_raw)
    panels = {p.get("id"): p for p in overview.get("panels", [])}
    assert {1, 2, 3, 4, 5, 6}.issubset(panels)
    assert 7 not in panels


def test_prometheus_rules_standardized_and_deduplicated() -> None:
    """Verify 8 modular PrometheusRule CRDs exist, have unique alert names, curated rules, and pass kustomize."""
    assert RULES_DIR.is_dir()
    all_alerts: dict[str, str] = {}

    for filename in EXPECTED_RULE_FILES:
        fpath = RULES_DIR / filename
        assert fpath.exists(), f"Missing rule file: {filename}"
        parsed = yaml.safe_load(fpath.read_text(encoding="utf-8"))
        assert parsed.get("apiVersion") == "monitoring.coreos.com/v1"
        assert parsed.get("kind") == "PrometheusRule"
        groups = parsed.get("spec", {}).get("groups", [])
        assert isinstance(groups, list) and groups
        for g in groups:
            assert g.get("name") and g.get("rules")
            assert g.get("name") != "servicegraph-cross-cluster"
            for r in g["rules"]:
                alert_name = r.get("alert")
                assert alert_name and alert_name != "CrossClusterCallFailureRateHigh"
                for field in ("expr", "for", "labels", "annotations"):
                    assert field in r
                assert r["labels"].get("severity") in ("critical", "warning", "info")
                assert alert_name not in all_alerts, f"Duplicate alert {alert_name}"
                all_alerts[alert_name] = filename

    assert "HostSystemdServiceCrashed" not in (RULES_DIR / "01-host-rules.yaml").read_text(encoding="utf-8")
    k8s_raw = (RULES_DIR / "02-kubernetes-rules.yaml").read_text(encoding="utf-8")
    assert "CrashLoopBackOff" in k8s_raw
    assert "increase(kube_pod_container_status_restarts_total[10m]) >= 1" in k8s_raw
    for essential in ("KubernetesNodeNotReady", "KubernetesPodCrashLooping", "KubernetesDeploymentReplicasMismatch", "KubernetesContainerOomKiller"):
        assert essential in all_alerts
    assert "SpokePodCrashLooping" not in all_alerts

    for essential_mysql in ("MysqlDown", "MysqlTooManyConnections", "MysqlSlowQueries", "MysqlHighThreadsRunning"):
        assert essential_mysql in all_alerts
    for removed_mysql in ("MysqlSlaveIoThreadNotRunning", "MysqlSlaveSqlThreadNotRunning", "MysqlSlaveReplicationLag"):
        assert removed_mysql not in all_alerts

    otel_raw = (RULES_DIR / "08-opentelemetry-collector-rules.yaml").read_text(encoding="utf-8")
    assert "otelcol_exporter_enqueue_failed_spans_total" not in otel_raw
    assert "otelcol_exporter_enqueue_failed_spans" in otel_raw
    assert "AIOpsAnomalyDetected" not in all_alerts

    kust = yaml.safe_load((RULES_DIR / "kustomization.yaml").read_text(encoding="utf-8"))
    assert sorted(kust.get("resources", [])) == sorted(EXPECTED_RULE_FILES)
    res = subprocess.run(["kubectl", "kustomize", str(RULES_DIR)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "kind: PrometheusRule" in res.stdout


def test_otel_edge_and_gateway_security_and_pipelines() -> None:
    """Verify OTel Edge & Gateway pipelines, kubeletstats TLS, tail_sampling, least-privilege RBAC, and split Services."""
    edge_cm = yaml.safe_load((OTEL_EDGE_DIR / "02-configmap.yaml").read_text(encoding="utf-8"))
    edge_cfg = yaml.safe_load(edge_cm["data"]["config.yaml"])

    receivers = edge_cfg["receivers"]
    for req in ("otlp", "hostmetrics", "kubeletstats", "filelog", "prometheus/internal", "k8s_cluster"):
        assert req in receivers, f"Missing receiver '{req}' in edge collector"
    ks = receivers["kubeletstats"]
    assert ks["endpoint"] == "https://${env:K8S_NODE_NAME}:10250"
    assert ks["insecure_skip_verify"] is False
    assert ks["ca_file"] == "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"
    assert {"node", "pod", "container"}.issubset(set(ks["metric_groups"]))

    assert "kubeletstats" in edge_cfg["service"]["pipelines"]["metrics"]["receivers"]
    assert "k8s_cluster" in edge_cfg["service"]["pipelines"]["metrics"]["receivers"]

    ts_policies = edge_cfg["processors"]["tail_sampling"]["policies"]
    assert any(p.get("type") == "status_code" and "ERROR" in p.get("status_code", {}).get("status_codes", []) for p in ts_policies)
    assert any(p.get("type") == "latency" and float(p.get("latency", {}).get("threshold_ms", 0)) >= 1500 for p in ts_policies)
    assert any(p.get("type") == "probabilistic" and float(p.get("probabilistic", {}).get("sampling_percentage", 0)) == 20.0 for p in ts_policies)
    traces_procs = edge_cfg["service"]["pipelines"]["traces"]["processors"]
    assert traces_procs[0] == "memory_limiter" and "tail_sampling" in traces_procs

    edge_dep = yaml.safe_load((OTEL_EDGE_DIR / "03-deployment.yaml").read_text(encoding="utf-8"))
    edge_c = edge_dep["spec"]["template"]["spec"]["containers"][0]
    env_vars = {e["name"]: e for e in edge_c["env"]}
    assert env_vars["K8S_NODE_NAME"]["valueFrom"]["fieldRef"]["fieldPath"] == "spec.nodeName"
    assert env_vars["CLOUD_REGION"]["value"] == "spoke-region"
    edge_cm_raw = (OTEL_EDGE_DIR / "02-configmap.yaml").read_text(encoding="utf-8")
    for var in ("CLUSTER_NAME", "CLOUD_PROVIDER", "CLOUD_REGION"):
        assert f"${{env:{var}}}" in edge_cm_raw
        assert f'"${{{var}}}"' not in edge_cm_raw

    for manifest_path, name in [(OTEL_GW_DIR / "04-deployment.yaml", "otel-collector-hub"), (OTEL_EDGE_DIR / "03-deployment.yaml", "otel-collector-spoke")]:
        doc = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        spec = doc["spec"]["template"]["spec"]
        c = next(x for x in spec["containers"] if x["name"] == "otel-collector")
        sc = c["securityContext"]
        assert sc.get("allowPrivilegeEscalation") is False, f"{name} allowPrivilegeEscalation"
        assert sc.get("readOnlyRootFilesystem") is True, f"{name} readOnlyRootFilesystem"
        assert "ALL" in [cap.upper() for cap in sc.get("capabilities", {}).get("drop", [])]
        tmp_mount = next((m for m in c.get("volumeMounts", []) if m.get("mountPath") == "/tmp"), None)
        assert tmp_mount is not None
        assert any(v.get("name") == tmp_mount["name"] and "emptyDir" in v for v in spec.get("volumes", []))

    gw_rbac_docs = [d for d in yaml.safe_load_all((OTEL_GW_DIR / "02-rbac.yaml").read_text(encoding="utf-8")) if d]
    gw_cr = next(d for d in gw_rbac_docs if d.get("kind") == "ClusterRole")
    gw_resources = [res for rule in gw_cr.get("rules", []) for res in rule.get("resources", [])]
    for forbidden in ("nodes/proxy", "nodes/stats", "nodes/spec"):
        assert forbidden not in gw_resources

    gw_svcs = [d for d in yaml.safe_load_all((OTEL_GW_DIR / "05-service.yaml").read_text(encoding="utf-8")) if d]
    lb = next(s for s in gw_svcs if s["metadata"]["name"] == "otel-collector-hub")
    assert lb["spec"]["type"] == "LoadBalancer"
    assert {p["port"] for p in lb["spec"]["ports"]} == {4317, 4318}
    metrics_svc = next(s for s in gw_svcs if s["metadata"]["name"] == "otel-collector-hub-metrics")
    assert metrics_svc["spec"]["type"] == "ClusterIP"
    assert {p["port"] for p in metrics_svc["spec"]["ports"]} == {8888, 8889}

    for cluster, expected_secret in (("aws", "aws-spoke-collector-tls"), ("azure", "azure-spoke-collector-tls")):
        patch = yaml.safe_load((REPO_ROOT / f"deploy/clusters/{cluster}/patches/patch-cluster-identity.yaml").read_text(encoding="utf-8"))
        certs_vol = next(v for v in patch["spec"]["template"]["spec"]["volumes"] if v["name"] == "certs")
        assert certs_vol["secret"]["secretName"] == expected_secret


def test_azure_mysql_receiver_pyrra_slos_and_alertmanager() -> None:
    """Verify Azure MySQL OTel receiver, Pyrra dual-pattern SLOs, and Alertmanager Helm values."""
    mysql_cm = yaml.safe_load((REPO_ROOT / "deploy/clusters/azure/patches/01-configmap-mysql-receiver.yaml").read_text(encoding="utf-8"))
    mysql_cfg = yaml.safe_load(mysql_cm["data"]["mysql.yaml"])
    assert mysql_cfg["receivers"]["mysql"]["endpoint"] == "teastore-db.teastore.svc.cluster.local:3306"
    assert "mysql" in mysql_cfg["service"]["pipelines"]["metrics"]["receivers"]
    assert "k8s_cluster" in mysql_cfg["service"]["pipelines"]["metrics"]["receivers"]

    pyrra_vals = yaml.safe_load((REPO_ROOT / "deploy/platform/slo/pyrra/values.yaml").read_text(encoding="utf-8"))
    assert pyrra_vals["image"]["tag"] == "v0.10.2"
    assert pyrra_vals["prometheusUrl"] == "http://thanos-query.monitoring.svc.cluster.local:9090"
    assert pyrra_vals["genericRules"]["enabled"] is True

    slos = [d for d in yaml.safe_load_all((REPO_ROOT / "deploy/platform/slo/pyrra/slos/teastore-slos.yaml").read_text(encoding="utf-8")) if d]
    pattern_a = [s for s in slos if s["spec"].get("alerting", {}).get("disabled") is True]
    pattern_b = [s for s in slos if not s["spec"].get("alerting", {}).get("disabled")]
    assert pattern_a and pattern_b
    for s in pattern_a:
        assert "pyrra.dev/cluster" in s["metadata"]["labels"] and "pyrra.dev/service" in s["metadata"]["labels"]
    for s in pattern_b:
        ind = s["spec"]["indicator"]
        key = "ratio" if "ratio" in ind else "latency"
        assert ind[key].get("grouping") == ["k8s_cluster_name", "service_name"]

    am_vals = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/alertmanager/values.yaml").read_text(encoding="utf-8"))
    for rec in am_vals["config"]["receivers"]:
        for wh in rec.get("webhook_configs", []):
            assert "timeout" not in wh, "Alertmanager WebhookConfig does not accept 'timeout' field"
