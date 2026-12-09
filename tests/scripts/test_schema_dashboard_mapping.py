"""Every metric used by dashboards/rules must appear in the observability contract mapping,
and every dashboard datasource variable must resolve to a provisioned datasource uid."""
import glob
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DASH = ROOT / "deploy/platform/observability/grafana/dashboards"
RULES = ROOT / "deploy/platform/observability/prometheus/rules"
DS = ROOT / "deploy/platform/observability/grafana/datasources/grafana-datasources.yaml"
CONTRACT = ROOT / "docs/architecture/observability-contract.md"

PREFIX = re.compile(
    r'(?<![\w.])((?:jvm|k8s|system|mysql|http|traces|otelcol|pyrra|thanos|certmanager|kube|kubelet|node|container)_[A-Za-z0-9_:]*|ALERTS)\b(?!\s*=)'
)
# label names that share a metric-like prefix
LABELS = {"k8s_cluster_name", "k8s_container_name", "k8s_namespace_name", "k8s_node_name",
          "k8s_pod_name", "jvm_gc_name", "jvm_memory_type"}


def _dashboard_exprs():
    def walk(panels):
        for p in panels:
            for t in p.get("targets", []) or []:
                if t.get("expr"):
                    yield t["expr"]
            yield from walk(p.get("panels", []))
    for f in sorted(DASH.glob("*.json")):
        yield from walk(json.loads(f.read_text(encoding="utf-8"))["panels"])


def _rule_exprs():
    for f in sorted(RULES.glob("*.yaml")):
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for g in d.get("spec", {}).get("groups", []):
            for r in g["rules"]:
                if "expr" in r:
                    yield r["expr"]


def test_all_metrics_are_mapped():
    contract = CONTRACT.read_text(encoding="utf-8")
    names = set()
    for e in list(_dashboard_exprs()) + list(_rule_exprs()):
        names.update(PREFIX.findall(re.sub(r'"[^"]*"', '""', e)))
    names -= LABELS
    missing = sorted(n for n in names if f"`{n}`" not in contract)
    assert not missing, f"metrics missing from observability-contract.md section 6: {missing}"


def test_dashboard_datasource_variables_resolve():
    ds = yaml.safe_load(yaml.safe_load(DS.read_text(encoding="utf-8"))["data"]["datasources.yaml"])
    uids = {d["uid"] for d in ds["datasources"]}
    for f in sorted(glob.glob(str(DASH / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        for v in d.get("templating", {}).get("list", []):
            if v.get("type") == "datasource":
                assert v["query"] in {"prometheus", "loki", "tempo"}, f
                assert v["current"]["value"] in uids, (f, v["name"])
