"""Unit tests verifying ADR alignment for OTel, Storage, Dashboard, Alerts, Pyrra, Robusta, TeaStore & Kyverno."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from infra.scripts.generate_command_center_dashboard import (
    build_dashboards,
    validate_dashboards,
)
from tests.scripts.validate_otel_rules import (
    HUB_CONFIG_PATH,
    SPOKE_CONFIG_PATH,
    extract_otel_yaml_from_configmap,
    validate_hub_architecture,
    validate_spoke_architecture,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_otel_split_pipeline_conforms_to_adr() -> None:
    spoke = extract_otel_yaml_from_configmap(SPOKE_CONFIG_PATH)
    hub = extract_otel_yaml_from_configmap(HUB_CONFIG_PATH)
    assert validate_spoke_architecture(spoke) == []
    assert validate_hub_architecture(hub) == []

    azure_patch = yaml.safe_load(
        (REPO_ROOT / "deploy/clusters/azure/patches/01-configmap-mysql-receiver.yaml").read_text(encoding="utf-8")
    )
    mysql_cfg = yaml.safe_load(azure_patch["data"]["mysql.yaml"])
    assert "spanmetrics" in mysql_cfg["service"]["pipelines"]["metrics"]["receivers"]
    assert "mysql" in mysql_cfg["service"]["pipelines"]["metrics"]["receivers"]

    # BLOCKER-1 regression check: Hub transform/normalize_cloud rejects unconditional overwrites
    broken_hub = yaml.safe_load(yaml.safe_dump(hub))
    broken_hub["processors"]["transform/normalize_cloud"]["trace_statements"][0]["statements"].append(
        'set(attributes["cloud.region"], "us-east-1") where attributes["cloud.provider"] == "aws"'
    )
    hub_errs = validate_hub_architecture(broken_hub)
    assert any("Unconditional overwrite" in e for e in hub_errs)


def test_prometheus_loki_tempo_storage_config() -> None:
    prom = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/prometheus/values.yaml").read_text(encoding="utf-8"))
    ps = prom["prometheus"]["prometheusSpec"]
    assert ps["disableCompaction"] is True
    assert ps["enableOTLPReceiver"] is True
    assert ps["tsdb"]["outOfOrderTimeWindow"] == "10m"
    for attr in ("k8s.cluster.name", "cloud.provider", "deployment.environment.name"):
        assert attr in ps["otlp"]["promoteResourceAttributes"]

    loki = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/loki/values.yaml").read_text(encoding="utf-8"))
    lc = loki["loki"]["limits_config"]
    assert lc["retention_period"] == "168h"
    assert any(
        s["period"] == "2160h"
        and all(j in s["selector"] for j in ("cicd-security", "alertmanager-history", "soar-audit", "cloud-audit"))
        for s in lc["retention_stream"]
    )
    assert loki["sidecar"]["rules"]["enabled"] is False
    rc = loki["loki"]["rulerConfig"]
    assert rc["alertmanager_url"] == "http://alertmanager.monitoring.svc.cluster.local:9093"
    assert rc["storage"]["type"] == "local"
    assert rc["storage"]["local"]["directory"] == "/etc/loki/rules"
    assert any(obj.get("metadata", {}).get("name") == "loki-alert-rules" for obj in loki.get("extraObjects", []))

    tempo = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/tempo/values.yaml").read_text(encoding="utf-8"))
    assert tempo["tempo"]["retention"] == "72h"
    assert tempo["tempo"]["storage"]["trace"]["block"]["version"] == "vParquet4"


def test_six_role_based_dashboards_and_invariants() -> None:
    dash_dir = REPO_ROOT / "deploy/platform/observability/grafana/dashboards"
    kust = yaml.safe_load((dash_dir / "kustomization.yaml").read_text(encoding="utf-8"))
    cm_names = [g["name"] for g in kust["configMapGenerator"]]
    assert cm_names == [
        "grafana-dashboard-01-command-center",
        "grafana-dashboard-02-observability-infra",
        "grafana-dashboard-03-devsecops-governance",
        "grafana-dashboard-04-app-performance",
        "grafana-dashboard-05-pipeline-storage",
        "grafana-dashboard-06-incident-investigation",
    ]
    files = [f for g in kust["configMapGenerator"] for f in g["files"]]
    assert files == [
        "01-command-center.json",
        "02-observability-infra.json",
        "03-devsecops-governance.json",
        "04-app-performance.json",
        "05-pipeline-storage.json",
        "06-incident-investigation.json",
    ]

    expected = build_dashboards()
    committed = {fname: json.loads((dash_dir / fname).read_text(encoding="utf-8")) for fname in files}
    assert validate_dashboards(committed) == []
    assert committed == expected


def test_paging_alerts_count_and_pyrra_single_user_pair() -> None:
    rules_dir = REPO_ROOT / "deploy/platform/observability/prometheus/rules"
    kust = yaml.safe_load((rules_dir / "kustomization.yaml").read_text(encoding="utf-8"))
    docs = [yaml.safe_load((rules_dir / f).read_text(encoding="utf-8")) for f in kust["resources"]]

    crit = [
        r["alert"]
        for d in docs
        for g in d["spec"]["groups"]
        for r in g["rules"]
        if r.get("alert") and r.get("labels", {}).get("severity") == "critical"
    ]
    assert 6 <= len(crit) <= 10, f"Expected 6-10 static critical alerts (+2 Pyrra = 8-12), got {crit}"
    for required in (
        "OTelCollectorDown",
        "HubGatewayDroppedSpansHigh",
        "PrometheusTargetDown",
        "ThanosSidecarUploadFailed",
        "CertificateExpiringSoon",
        "CrossClusterReachabilityDown",
        "MySQLDown",
    ):
        assert required in crit

    pyrra_docs = [
        d for d in yaml.safe_load_all((REPO_ROOT / "deploy/platform/slo/pyrra/slos/teastore-slos.yaml").read_text(encoding="utf-8")) if d
    ]
    assert len(pyrra_docs) == 1
    slo = pyrra_docs[0]
    assert slo["metadata"]["name"] == "teastore-app-availability"
    assert slo["spec"]["window"] == "24h"
    assert not slo["spec"].get("alerting", {}).get("disabled", False)
    assert 'span_kind="SPAN_KIND_SERVER"' in slo["spec"]["indicator"]["ratio"]["errors"]["metric"]
    assert 'span_kind="SPAN_KIND_SERVER"' in slo["spec"]["indicator"]["ratio"]["total"]["metric"]


def test_alertmanager_and_robusta_readonly_hardening() -> None:
    am = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/alertmanager/values.yaml").read_text(encoding="utf-8"))["config"]
    recv_names = {r["name"] for r in am["receivers"]}
    assert {"loki-history", "robusta-webhook", "null"} <= recv_names
    warning_routes = [r for r in am["route"]["routes"] if "warning" in str(r.get("matchers"))]
    assert warning_routes and all(r["receiver"] == "null" for r in warning_routes)

    rob = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/robusta/values.yaml").read_text(encoding="utf-8"))
    assert rob["kubewatch"]["enabled"] is False
    assert rob["runner"]["rbac"]["disableCreateFromServiceAccount"] is True
    forbidden_verbs = {"create", "update", "patch", "delete", "deletecollection", "*"}
    for rule in rob["runner"]["overrideClusterRoles"]:
        assert not (set(rule["verbs"]) & forbidden_verbs)
        assert "secrets" not in rule["resources"]


def test_teastore_jvm_mysql_and_policy_exceptions() -> None:
    expected_mem = {
        "aws-spoke/01-registry-deployment.yaml": ("512Mi", "-XX:MaxRAMPercentage=65.0"),
        "aws-spoke/02-auth-deployment.yaml": ("640Mi", "-XX:MaxRAMPercentage=50.0"),
        "aws-spoke/03-image-deployment.yaml": ("640Mi", "-XX:MaxRAMPercentage=65.0"),
        "aws-spoke/04-recommender-deployment.yaml": ("768Mi", "-XX:MaxRAMPercentage=65.0"),
        "aws-spoke/05-webui-deployment.yaml": ("768Mi", "-XX:MaxRAMPercentage=50.0"),
        "azure-spoke/02-persistence-deployment.yaml": ("640Mi", "-XX:MaxRAMPercentage=50.0"),
    }
    for rel, (mem_limit, ram_pct) in expected_mem.items():
        doc = yaml.safe_load((REPO_ROOT / "deploy/workloads/teastore" / rel).read_text(encoding="utf-8"))
        c = doc["spec"]["template"]["spec"]["containers"][0]
        envs = {e["name"]: e.get("value", "") for e in c["env"]}
        assert "CATALINA_OPTS" not in envs
        assert ram_pct in envs["JAVA_TOOL_OPTIONS"]
        assert "-Xmx192m" not in envs["JAVA_TOOL_OPTIONS"]
        assert c["resources"]["limits"]["memory"] == mem_limit

    mysql = yaml.safe_load((REPO_ROOT / "deploy/workloads/teastore/azure-spoke-data/01-mysql-statefulset.yaml").read_text(encoding="utf-8"))
    pod_spec = mysql["spec"]["template"]["spec"]
    assert pod_spec["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
    mc = pod_spec["containers"][0]
    assert "--innodb-buffer-pool-size=256M" in mc["args"]
    assert mc["securityContext"]["allowPrivilegeEscalation"] is False

    ex_mysql = yaml.safe_load((REPO_ROOT / "deploy/policies/kyverno/06-policy-exception-mysql.yaml").read_text(encoding="utf-8"))
    policy_names = [p["name"] for p in ex_mysql["spec"]["policyRefs"]]
    assert "disallow-privilege-escalation" not in policy_names
    assert "@sha256:" in ex_mysql["spec"]["matchConditions"][0]["expression"]

    ex_tomcat = yaml.safe_load((REPO_ROOT / "deploy/policies/kyverno/07-policy-exception-teastore-tomcat.yaml").read_text(encoding="utf-8"))
    assert "@sha256:" in ex_tomcat["spec"]["matchConditions"][0]["expression"]
    assert "object.metadata.labels['app']" in ex_tomcat["spec"]["matchConditions"][0]["expression"]


def test_robusta_oom_enrichment_and_url_separation() -> None:
    robusta = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/robusta/values.yaml").read_text(encoding="utf-8"))
    assert robusta["globalConfig"]["prometheus_url"] == "http://thanos-query.monitoring.svc.cluster.local:9090"
    assert robusta["globalConfig"]["loki_url"] == "http://loki.monitoring.svc.cluster.local:3100"
    assert robusta["globalConfig"]["grafana_url"] == "http://127.0.0.1:3000"
    assert robusta["playbookRepos"]["multicloud_playbooks"]["pip_install"] is False

    kust = yaml.safe_load(
        (REPO_ROOT / "deploy/platform/alerting/robusta/kustomization.yaml").read_text(encoding="utf-8")
    )
    assert kust["namespace"] == "monitoring"
    assert "01-configmap-scheduled-jobs.yaml" in kust["resources"]
    assert kust["generatorOptions"]["disableNameSuffixHash"] is True
    cm_gen = next(g for g in kust["configMapGenerator"] if g["name"] == "robusta-custom-playbooks")
    assert cm_gen["files"] == [
        "playbooks/__init__.py",
        "playbooks/grafana_links.py",
        "playbooks/loki_logs.py",
    ]
    assert not (REPO_ROOT / "deploy/platform/alerting/robusta/02-configmap-custom-playbooks.yaml").exists()

    pb_map = {p["name"]: p for p in robusta["customPlaybooks"]}
    core_triggers = [t["on_prometheus_alert"]["alert_name"] for t in pb_map["CorePagingAlertEnrichment"]["triggers"]]
    assert "PodOOMKilled" not in core_triggers
    assert "HubPodOOMKilled" not in core_triggers
    assert "SpokePodOOMKilled" not in core_triggers
    for required_alert in (
        "MySQLDown",
        "OTelCollectorDown",
        "HubGatewayDroppedSpansHigh",
        "PrometheusTargetDown",
        "ThanosSidecarUploadFailed",
        "CertificateExpiringSoon",
        "CrossClusterReachabilityDown",
        "TeaStorePersistenceDown",
    ):
        assert required_alert in core_triggers

    assert "OomEventAlertEnrichment" in pb_map
    oom_pb = pb_map["OomEventAlertEnrichment"]
    oom_triggers = [t["on_prometheus_alert"]["alert_name"] for t in oom_pb["triggers"]]
    assert oom_triggers == ["HubPodOOMKilled", "SpokePodOOMKilled"]

    env_map = {e["name"]: e for e in robusta["runner"]["additional_env_vars"]}
    assert "GITHUB_PAT" not in env_map
    assert "GITHUB_REPO" not in env_map
    assert env_map["GRAFANA_EXTERNAL_URL"]["valueFrom"]["secretKeyRef"] == {
        "name": "robusta-secrets",
        "key": "GRAFANA_EXTERNAL_URL",
        "optional": True,
    }
    assert robusta["runner"]["securityContext"]["container"]["readOnlyRootFilesystem"] is True

    for promql_pb in ("PyrraErrorBudgetBurnEnrichment", "CorePagingAlertEnrichment"):
        actions = pb_map[promql_pb]["actions"]
        assert any("graph_enricher" in a for a in actions)

    for logql_pb in ("OomEventAlertEnrichment", "SoarQuarantineEnrichment", "SoarBlockIpEnrichment"):
        actions = pb_map[logql_pb]["actions"]
        assert not any("graph_enricher" in a for a in actions)

    for pb in robusta["customPlaybooks"]:
        actions = pb["actions"]
        assert any("incident_enrichment_action" in a for a in actions)
        assert not any("button_enricher" in a for a in actions)
        assert not any("template_enricher" in a for a in actions)

    oom_action = next(a["incident_enrichment_action"] for a in oom_pb["actions"] if "incident_enrichment_action" in a)
    assert oom_action["mode"] == "oom"

    playbooks_dir = REPO_ROOT / "deploy/platform/alerting/robusta/playbooks"
    gl_text = (playbooks_dir / "grafana_links.py").read_text(encoding="utf-8")
    ll_text = (playbooks_dir / "loki_logs.py").read_text(encoding="utf-8")
    for token in ("def extract_promql_from_generator_url", "def resolve_time_window", "def build_explore_url", "def build_d06_url"):
        assert token in gl_text
    for token in (
        "def incident_enrichment_action",
        "def _redact_line",
        "def _strip_alert_labels_enrichment",
        "from .grafana_links import",
        'service_name="otel-collector-spoke"',
        "oom-diagnostics.txt",
        "recent-error-logs.txt",
    ):
        assert token in ll_text


def test_minio_init_job_enables_raw_versioning_and_tempo_ilm_only() -> None:
    job = yaml.safe_load((REPO_ROOT / "deploy/platform/storage/minio/07-job-init-buckets.yaml").read_text(encoding="utf-8"))
    pod_spec = job["spec"]["template"]["spec"]
    init_names = [c["name"] for c in pod_spec["initContainers"]]
    assert init_names == ["create-buckets", "raw-versioning", "raw-ilm", "raw-otlp-ilm"]
    assert pod_spec["containers"][0]["name"] == "tempo-ilm"

    all_c = [*pod_spec["initContainers"], *pod_spec["containers"]]
    for c in all_c:
        assert c["image"].startswith("cgr.dev/chainguard/minio-client@sha256:")
        assert any(e["name"] == "MC_HOST_local" for e in c["env"])

    raw_ver_args = " ".join(pod_spec["initContainers"][1]["args"])
    assert "version enable local/raw" in raw_ver_args
    assert "thanos" not in raw_ver_args and "loki" not in raw_ver_args and "tempo" not in raw_ver_args
    raw_otlp_args = " ".join(pod_spec["initContainers"][3]["args"])
    assert "--prefix otlp-normalized/" in raw_otlp_args
    assert "--expire-days 7" in raw_otlp_args
    assert "forensics" not in raw_otlp_args
    assert "local/tempo" in " ".join(pod_spec["containers"][0]["args"])


def test_k8s_manifest_srp_and_naming() -> None:
    """Enforce SRP (1 resource per file) and numeric prefix naming for hand-authored manifests."""
    multi_doc_allowlist = {
        "deploy/platform/security/pki/01-root-ca.yaml",
        "deploy/platform/security/pki/02-otel-certificates.yaml",
        "deploy/platform/slo/pyrra/slos/teastore-slos.yaml",
        "deploy/platform/telemetry/otel-collector/edge/01-rbac.yaml",
        "deploy/platform/telemetry/otel-collector/gateway/02-rbac.yaml",
        "deploy/platform/telemetry/otel-collector/gateway/05-service.yaml",
        "deploy/policies/admission-cel/01-disallow-latest-tag.yaml",
        "deploy/policies/admission-cel/02-require-resource-limits.yaml",
        "deploy/policies/admission-cel/03-disallow-root-user.yaml",
        "deploy/policies/admission-cel/04-disallow-privilege-escalation.yaml",
        "deploy/policies/admission-cel/05-require-health-probes.yaml",
    }
    name_re = re.compile(r"^\d{2}-[a-z0-9-]+\.yaml$")
    for p in sorted((REPO_ROOT / "deploy").rglob("*.yaml")):
        rel = p.relative_to(REPO_ROOT).as_posix()
        if p.name in ("kustomization.yaml", "values.yaml") or "/patches/" in rel:
            continue
        if rel in multi_doc_allowlist:
            continue
        docs = [d for d in yaml.safe_load_all(p.read_text(encoding="utf-8")) if isinstance(d, dict)]
        assert len(docs) == 1, f"SRP violation: expected 1 resource in {rel}, found {len(docs)}"
        if rel.startswith(("deploy/workloads/", "deploy/policies/")):
            assert name_re.match(p.name), f"Expected NN-name.yaml naming convention for {rel}"


def _duration_to_seconds(val: str) -> int:
    m = re.fullmatch(r"(\d+)([smh])", str(val).strip())
    assert m, f"Unsupported duration format: {val!r}"
    n, unit = int(m.group(1)), m.group(2)
    return n * {"s": 1, "m": 60, "h": 3600}[unit]


def test_promql_rate_window_and_alert_for() -> None:
    """Enforce rate()/increase() window >= 4*15s (60s) and alert for: >= 2*15s (30s)."""
    rules_dir = REPO_ROOT / "deploy/platform/observability/prometheus/rules"
    kust = yaml.safe_load((rules_dir / "kustomization.yaml").read_text(encoding="utf-8"))
    for fname in kust["resources"]:
        doc = yaml.safe_load((rules_dir / fname).read_text(encoding="utf-8"))
        for grp in doc["spec"]["groups"]:
            for rule in grp["rules"]:
                expr = str(rule.get("expr", ""))
                for win in re.findall(r"\[(\d+[smh])\]", expr):
                    assert _duration_to_seconds(win) >= 60, (
                        f"PromQL window '{win}' < 60s (4x scrape_interval) in {fname}"
                    )
                if "for" in rule:
                    assert _duration_to_seconds(rule["for"]) >= 30, (
                        f"Alert '{rule.get('alert')}' for='{rule['for']}' < 30s in {fname}"
                    )


def test_no_unauthorized_cluster_admin_bindings() -> None:
    """Forbid granting cluster-admin via ClusterRoleBinding in deploy/."""
    for p in sorted((REPO_ROOT / "deploy").rglob("*.yaml")):
        for doc in yaml.safe_load_all(p.read_text(encoding="utf-8")):
            if isinstance(doc, dict) and doc.get("kind") == "ClusterRoleBinding":
                role_name = (doc.get("roleRef") or {}).get("name", "")
                assert role_name != "cluster-admin", f"Unauthorized cluster-admin binding in {p}"


def test_soar_network_policies_quarantine_and_runner_rbac() -> None:
    core_np = yaml.safe_load(
        (REPO_ROOT / "deploy/policies/network/common/11-allow-core-traffic-networkpolicy.yaml").read_text(encoding="utf-8")
    )
    assert any(
        e.get("key") == "quarantine" and e.get("operator") == "NotIn" and e.get("values") == ["true"]
        for e in core_np["spec"]["podSelector"].get("matchExpressions", [])
    )
    for rule in core_np["spec"]["ingress"]:
        for peer in rule.get("from", []):
            assert "ipBlock" not in peer, "allow-core-traffic must not open external ipBlock to teastore-webui:8080"
            if "podSelector" in peer and "namespaceSelector" not in peer:
                assert any(
                    e.get("key") == "quarantine" and e.get("operator") == "NotIn" and e.get("values") == ["true"]
                    for e in peer["podSelector"].get("matchExpressions", [])
                )

    spokes_kust = yaml.safe_load((REPO_ROOT / "deploy/policies/spokes/kustomization.yaml").read_text(encoding="utf-8"))
    hub_kust = yaml.safe_load((REPO_ROOT / "deploy/policies/hub/kustomization.yaml").read_text(encoding="utf-8"))
    assert "16-dynamic-ip-blocklist-networkpolicy.yaml" in spokes_kust["resources"]
    assert "16-dynamic-ip-blocklist-networkpolicy.yaml" not in hub_kust["resources"]

    role = yaml.safe_load((REPO_ROOT / "deploy/policies/spokes/21-soar-remediator-role.yaml").read_text(encoding="utf-8"))
    np_rule = next(r for r in role["rules"] if "networkpolicies" in r.get("resources", []))
    assert np_rule["resourceNames"] == ["dynamic-ip-blocklist"]


def test_otel_timestamp_normalization_and_hub_received_time() -> None:
    edge_j2 = REPO_ROOT / "telemetry-contracts/templates/registry/collector/02-configmap.yaml.j2"
    hub_j2 = REPO_ROOT / "telemetry-contracts/templates/registry/hub-collector/hub-configmap.yaml.j2"
    assert edge_j2.read_text(encoding="utf-8") == SPOKE_CONFIG_PATH.read_text(encoding="utf-8")
    assert hub_j2.read_text(encoding="utf-8") == HUB_CONFIG_PATH.read_text(encoding="utf-8")

    spoke = extract_otel_yaml_from_configmap(SPOKE_CONFIG_PATH)
    hub = extract_otel_yaml_from_configmap(HUB_CONFIG_PATH)

    first_op = spoke["receivers"]["filelog"]["operators"][0]
    assert first_op["timestamp"]["parse_from"] == "attributes.time"
    ts_stmts = spoke["processors"]["transform/normalize_timestamp"]["log_statements"][0]["statements"]
    assert "set(time, observed_time) where time_unix_nano == 0" in ts_stmts
    assert "transform/normalize_timestamp" in spoke["service"]["pipelines"]["logs"]["processors"]
    assert "transform/normalize_timestamp" in spoke["service"]["pipelines"]["logs/k8s_events"]["processors"]

    norm = hub["processors"]["transform/normalize_cloud"]
    log_stmts = [s for b in norm["log_statements"] if b.get("context") == "log" for s in b.get("statements", [])]
    span_stmts = [s for b in norm["trace_statements"] if b.get("context") == "span" for s in b.get("statements", [])]
    expected_stmt = 'set(attributes["multicloud.hub.received_time"], UnixMilli(Now())) where attributes["multicloud.hub.received_time"] == nil'
    assert expected_stmt in log_stmts
    assert expected_stmt in span_stmts
    assert not any(s.startswith("set(time,") for s in log_stmts + span_stmts)
