"""Offline unit tests for infra/scripts/run_ablation_benchmark.py."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from infra.scripts import run_ablation_benchmark as bench


def test_presets_and_overrides_validation() -> None:
    steady = bench.resolve_run_config(preset="steady-300", users=None, spawn_rate=None, duration_sec=None)
    assert steady == {"users": 300, "spawn_rate": 10, "duration_sec": 300}

    soak = bench.resolve_run_config(preset="soak-500", users=None, spawn_rate=None, duration_sec=None)
    assert soak == {"users": 500, "spawn_rate": 10, "duration_sec": 900}

    custom = bench.resolve_run_config(preset="steady-300", users=400, spawn_rate=20, duration_sec=600)
    assert custom == {"users": 400, "spawn_rate": 20, "duration_sec": 600}

    with pytest.raises(ValueError):
        bench.resolve_run_config(preset="steady-300", users=0, spawn_rate=10, duration_sec=300)
    with pytest.raises(ValueError):
        bench.resolve_run_config(preset="steady-300", users=300, spawn_rate=500, duration_sec=300)
    with pytest.raises(ValueError):
        bench.resolve_run_config(preset="steady-300", users=300, spawn_rate=10, duration_sec=5)


def test_dry_run_writes_json_csv_and_markdown(tmp_path: Path) -> None:
    out_dir = tmp_path / "bench"
    rc = bench.main([
        "--mode", "split-pipeline",
        "--preset", "soak-500",
        "--output-dir", str(out_dir),
        "--dry-run",
    ])
    assert rc == 0

    json_path = out_dir / "results.json"
    csv_path = out_dir / "summary.csv"
    md_path = out_dir / "report.md"
    assert json_path.exists() and csv_path.exists() and md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["mode"] == "split-pipeline"
    assert data["preset"] == "soak-500"
    assert data["users"] == 500
    assert data["duration_sec"] == 900
    assert data["timestamp"].endswith("Z")
    assert data["dry_run"] is True
    assert "hub_spoke_mem_bytes" in data["metrics"]
    assert "span_send_failed_total" in data["metrics"]

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["mode"] == "split-pipeline"
    assert rows[0]["users"] == "500"

    md_text = md_path.read_text(encoding="utf-8")
    assert "# Ablation Benchmark Report" in md_text
    assert "| WebUI P50 / P95 / P99 (ms) |" in md_text
    assert "| PodOOMKilled Events |" in md_text


def test_parse_locust_stats_csv(tmp_path: Path) -> None:
    csv_file = tmp_path / "stats.csv"
    csv_file.write_text(
        "Type,Name,Request Count,Failure Count,50%,95%,99%\n"
        "GET,/home,100,2,20,80,150\n"
        ",Aggregated,100,2,25,95,180\n",
        encoding="utf-8",
    )
    parsed = bench.parse_locust_stats_csv(csv_file)
    assert parsed["p50_ms"] == 25.0
    assert parsed["p95_ms"] == 95.0
    assert parsed["p99_ms"] == 180.0
    assert parsed["error_rate_pct"] == 2.0
    assert parsed["requests_total"] == 100.0
