"""Thin wrapper re-exporting the canonical TeaStore Locust workload.

Canonical definition: deploy/workloads/teastore/loadgen/locustfile.py
"""
from pathlib import Path
import runpy

_CANONICAL = Path(__file__).resolve().parents[2] / "deploy/workloads/teastore/loadgen/locustfile.py"
globals().update(runpy.run_path(str(_CANONICAL)))
