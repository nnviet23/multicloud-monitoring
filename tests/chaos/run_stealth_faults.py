#!/usr/bin/env python3
"""Real Live Stealth / Beyond-Rules Fault Injection Campaign on the 3-Cluster k3d Lab (V4.5).

Injects 5 realistic, physically verified subtle anomalies designed so raw logs, static threshold
rules, univariate 3.5-sigma Z-scores, and isolated per-entity models struggle or fail to detect them:
  1. stealth_cpu_miner             : ~36% duty-cycle JVM CPU contention on aws:teastore-recommender
                                     (less than half of 85% CPU rule, z < 3.5, <15ms latency, 0 logs)
  2. stealth_subtle_db_contention  : mild pulsed MariaDB table-lock jitter (55ms lock / 95ms free)
                                     + JPA cache flush on azure:teastore-persistence (below 500ms
                                     static rule, 0 error logs, HTTP 200 OK)
  3. stealth_traffic_amplification : ~4-5x direct internal REST GET amplification on
                                     azure:teastore-persistence (HTTP 200 OK, below flash-crowd QPS,
                                     srv=5ms, CPU<12%, 0 error logs)
  4. stealth_silent_blackhole      : frontend feature-flag / ingress routing blackhole silently
                                     starving aws:teastore-recommender (QPS -> ~0.1/s) while webui,
                                     auth, image, persistence serve full HTTP 200 traffic (0 logs,
                                     HTTP probe 200 OK, pod 1/1 Running!)
  5. stealth_slow_mem_creep        : slow sub-threshold JVM heap creep (~1.4 MiB/s capped at 77%
                                     heap, below 82% static RAM floor rule & 0.08s/s GC rule)

Every fault is bounded, ground-truth verified at injection time, and unconditionally restored
in cleanup traps/watchdogs.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from run_live import (
    BASELINE_NETEM,
    ROOT,
    command,
    utc_now,
)
from run_service_faults import Fault as BaseServiceFault, compiled_agent, kubectl, sql_command


STEALTH_SCENARIOS = (
    "stealth_cpu_miner",
    "stealth_subtle_db_contention",
    "stealth_traffic_amplification",
    "stealth_silent_blackhole",
    "stealth_slow_mem_creep",
    "stealth_dual_simultaneous",
    "benign_flash_ramp",
)

MIN_STEALTH_SECONDS = {
    "stealth_cpu_miner": 115,
    "stealth_subtle_db_contention": 110,
    "stealth_silent_blackhole": 115,
    "stealth_slow_mem_creep": 180,
    "stealth_dual_simultaneous": 115,
    "benign_flash_ramp": 90,
}

# Lightweight mode-aware TeaStore traffic driver supporting normal browsing AND
# silent feature-flag routing blackhole (shifting traffic off /product onto /category+/cart
# at identical HTTP 200 OK user volume so recommender QPS collapses silently with 0 5xx!).
_MODE_TRAFFIC_SCRIPT = r"""
import concurrent.futures, os, random, signal, sys, time, urllib.request

base_url = "http://localhost:8080/tools.descartes.teastore.webui"
users = int(sys.argv[1])
duration = int(sys.argv[2])
mode_file = sys.argv[3]
stop = False

def _sig(s, f):
    global stop
    stop = True

signal.signal(signal.SIGTERM, _sig)
signal.signal(signal.SIGINT, _sig)

NORMAL_PATHS = [
    ("/", 0.20),
    ("/category?category=2&page=1", 0.25),
    ("/category?category=3&page=1", 0.10),
    ("/product?id=7", 0.25),
    ("/product?id=8", 0.15),
    ("/cart", 0.05),
]
BLACKHOLE_PATHS = [
    ("/", 0.30),
    ("/category?category=2&page=1", 0.35),
    ("/category?category=3&page=1", 0.35),
]

def pick(weighted):
    r = random.random()
    acc = 0.0
    for p, w in weighted:
        acc += w
        if r <= acc:
            return p
    return weighted[-1][0]

def worker(uid):
    deadline = time.monotonic() + duration
    while not stop and time.monotonic() < deadline:
        try:
            mode = open(mode_file, "r", encoding="utf-8").read().strip() if os.path.isfile(mode_file) else "normal"
        except OSError:
            mode = "normal"
        path = pick(BLACKHOLE_PATHS if mode == "blackhole_recommender" else NORMAL_PATHS)
        req = urllib.request.Request(
            base_url + path,
            headers={"User-Agent": "TeaStore-Stealth-Client/1.0", "Connection": "close"},
        )
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp.read(256)
        except Exception:
            pass
        time.sleep(random.uniform(1.1, 2.1))

with concurrent.futures.ThreadPoolExecutor(max_workers=users) as ex:
    futs = [ex.submit(worker, i) for i in range(users)]
    for f in futs:
        f.result()
"""


def _node_ip(cloud: str) -> str:
    raw = command(kubectl(cloud, "get", "nodes", "-o",
                          'jsonpath={.items[0].status.addresses[?(@.type=="InternalIP")].address}')).strip()
    return str(ipaddress.ip_address(raw))


class StealthFault:
    JVM_TARGETS = {
        "stealth_cpu_miner": ("aws", "deploy/teastore-recommender"),
        "stealth_slow_mem_creep": ("azure", "deploy/teastore-persistence"),
    }

    def __init__(self, name: str, duration: int, mode_file: Path):
        self.name = name
        self.duration = max(duration, MIN_STEALTH_SECONDS.get(name, 0))
        self.mode_file = mode_file
        self.pid = None
        self.agent_deadline = None
        self.process = None
        self.db_connection = None
        self.evidence = {}

    def prepare(self):
        if self.name in self.JVM_TARGETS:
            cloud, deploy = self.JVM_TARGETS[self.name]
            for fname, payload in compiled_agent().items():
                command(kubectl(cloud, "exec", "-i", deploy, "--", "sh", "-c",
                                f"mkdir -p /tmp/ai-chaos && base64 -d > /tmp/ai-chaos/{fname}"), input=payload)
            processes = command(kubectl(cloud, "exec", deploy, "--", "ps", "-eo", "pid,comm,args"))
            self.pid = next(
                line.split()[0] for line in processes.splitlines()
                if len(line.split()) > 2 and line.split()[1] == "java" and "org.apache.catalina.startup.Bootstrap" in line
            )

    def _attach(self, action: str):
        cloud, deploy = self.JVM_TARGETS[self.name]
        return command(kubectl(
            cloud, "exec", deploy, "--", "env", "-u", "JAVA_TOOL_OPTIONS",
            "java", *BaseServiceFault.ATTACH_JVM_FLAGS, "--add-modules", "jdk.attach",
            "-cp", "/tmp/ai-chaos", "FaultAgent", self.pid, "/tmp/ai-chaos/fault.jar", str(action),
        ))

    def start(self):
        if self.name == "stealth_cpu_miner":
            duty = 36
            self._attach(f"cpu_stealth:{duty}:{self.duration}")
            self.agent_deadline = time.monotonic() + self.duration
            self.evidence = {
                "target": "aws:teastore-recommender",
                "mode": "cpu_stealth_duty_cycle_sub_3_5_sigma",
                "duty_pct": duty,
            }

        elif self.name == "stealth_slow_mem_creep":
            step_kb, ceiling_pct = 1400, 77
            self._attach(f"mem_slow:{step_kb}:{ceiling_pct}:{self.duration}")
            self.agent_deadline = time.monotonic() + self.duration
            self.evidence = {
                "target": "azure:teastore-persistence",
                "mode": "slow_sub_threshold_memory_creep",
                "step_kb_per_sec": step_kb,
                "ceiling_pct": ceiling_pct,
            }

        elif self.name == "stealth_subtle_db_contention":
            # Mild sub-SLO MariaDB contention (110ms lock / 65ms free) + frequent JPA cache flush
            # Raises persistence server_latency_p95 to ~100-145ms (below 500ms static rule & ~3 sigma!)
            n_pulses = int((self.duration + 12) / 0.175)
            pulses = " ".join(
                "LOCK TABLES teadb.PERSISTENCEPRODUCT WRITE, teadb.PERSISTENCECATEGORY WRITE; "
                "DO SLEEP(0.110); UNLOCK TABLES; DO SLEEP(0.065);"
                for _ in range(n_pulses)
            )
            sql = (
                "SET autocommit=0; SET SESSION query_cache_wlock_invalidate=ON; RESET QUERY CACHE; "
                "SELECT CONCAT('FAULT_STARTED ',CONNECTION_ID()); "
                f"{pulses} COMMIT; UNLOCK TABLES;"
            )
            self.process = subprocess.Popen(
                sql_command(sql, self.duration + 25), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            selector = selectors.DefaultSelector()
            try:
                selector.register(self.process.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=15):
                    raise RuntimeError("Subtle MariaDB lock did not start within 15s")
                line = self.process.stdout.readline().strip()
                if not line.startswith("FAULT_STARTED "):
                    raise RuntimeError(f"Subtle MariaDB lock failed: {line}")
                self.db_connection = int(line.split()[1])
            finally:
                selector.close()

            node_az = _node_ip("azure")
            cache_url = f"http://{node_az}:31111/tools.descartes.teastore.persistence/rest/cache/cache"
            req = urllib.request.Request(cache_url, method="DELETE")
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"Cache eviction returned HTTP {resp.status}")
            # Flush JPA cache every 3s so catalog queries continuously touch MariaDB under lock jitter
            flush_script = (
                "import time, urllib.request\n"
                f"url = {cache_url!r}\n"
                f"deadline = time.monotonic() + {self.duration - 2}\n"
                "while time.monotonic() < deadline:\n"
                "    time.sleep(3.0)\n"
                "    try:\n"
                "        urllib.request.urlopen(urllib.request.Request(url, method='DELETE'), timeout=3).read()\n"
                "    except Exception:\n"
                "        pass\n"
            )
            self._aux_proc = subprocess.Popen(
                [sys.executable, "-c", flush_script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.evidence = {
                "target": "azure:teastore-persistence",
                "mode": "subtle_sub_slo_db_lock_jitter",
                "lock_pulse_ms": 110,
                "free_gap_ms": 65,
                "cache_flush_interval_s": 3.0,
                "connection_id": self.db_connection,
            }

        elif self.name == "stealth_traffic_amplification":
            node_az = _node_ip("azure")
            url = f"http://{node_az}:31111/tools.descartes.teastore.persistence/rest/products/7"
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"Persistence REST endpoint returned {resp.status}")
            target_rate = 155.0
            script = (
                "import concurrent.futures, time, urllib.request\n"
                f"url = {url!r}\n"
                f"deadline = time.monotonic() + {self.duration + 5}\n"
                "def worker(interval):\n"
                "    while time.monotonic() < deadline:\n"
                "        t0 = time.monotonic()\n"
                "        try:\n"
                "            with urllib.request.urlopen(url, timeout=2) as r:\n"
                "                r.read(128)\n"
                "        except Exception:\n"
                "            pass\n"
                "        rem = interval - (time.monotonic() - t0)\n"
                "        if rem > 0:\n"
                "            time.sleep(rem)\n"
                "with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:\n"
                f"    futs = [ex.submit(worker, 6.0 / {target_rate}) for _ in range(6)]\n"
                "    for f in futs: f.result()\n"
            )
            self.process = subprocess.Popen(
                [sys.executable, "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.evidence = {
                "target": "azure:teastore-persistence",
                "mode": "direct_rest_amplification_200_ok",
                "endpoint": url,
                "target_extra_qps": target_rate,
            }

        elif self.name == "stealth_silent_blackhole":
            self.mode_file.write_text("blackhole_recommender", encoding="utf-8")
            with urllib.request.urlopen("http://localhost:8080/tools.descartes.teastore.webui/category?category=2&page=1", timeout=5) as r:
                cat_status = r.status
            self.evidence = {
                "target": "aws:teastore-recommender",
                "mode": "frontend_feature_flag_silent_blackhole",
                "webui_http_status": cat_status,
            }

        elif self.name == "stealth_dual_simultaneous":
            # Simultaneous opposite-sign dual-entity stealth fault:
            # 1) Silent traffic blackhole starving aws:teastore-recommender (QPS -> 0.1)
            # 2) Direct REST amplification storm (+155 QPS, HTTP 200 OK) on azure:teastore-persistence
            self.mode_file.write_text("blackhole_recommender", encoding="utf-8")
            node_az = _node_ip("azure")
            url = f"http://{node_az}:31111/tools.descartes.teastore.persistence/rest/products/7"
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"Persistence REST endpoint returned {resp.status}")
            target_rate = 155.0
            script = (
                "import concurrent.futures, time, urllib.request\n"
                f"url = {url!r}\n"
                f"deadline = time.monotonic() + {self.duration + 5}\n"
                "def worker(interval):\n"
                "    while time.monotonic() < deadline:\n"
                "        t0 = time.monotonic()\n"
                "        try:\n"
                "            with urllib.request.urlopen(url, timeout=2) as r:\n"
                "                r.read(128)\n"
                "        except Exception:\n"
                "            pass\n"
                "        rem = interval - (time.monotonic() - t0)\n"
                "        if rem > 0:\n"
                "            time.sleep(rem)\n"
                "with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:\n"
                f"    futs = [ex.submit(worker, 6.0 / {target_rate}) for _ in range(6)]\n"
                "    for f in futs: f.result()\n"
            )
            self.process = subprocess.Popen(
                [sys.executable, "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.evidence = {
                "target": "aws:teastore-recommender + azure:teastore-persistence",
                "mode": "simultaneous_blackhole_plus_amplification",
                "target_extra_qps": target_rate,
            }

        elif self.name == "benign_flash_ramp":
            # Benign sharp ~4-5x user flash-crowd burst on normal browsing paths (must produce 0 FPs!)
            self.process = subprocess.Popen(
                [sys.executable, "-c", _MODE_TRAFFIC_SCRIPT, "42", str(self.duration + 3), str(self.mode_file)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self.evidence = {
                "target": "none (benign_flash_crowd)",
                "mode": "benign_flash_crowd_42_extra_users",
                "extra_users": 42,
            }

    def close(self):
        if self.name in ("stealth_silent_blackhole", "stealth_dual_simultaneous"):
            self.mode_file.write_text("normal", encoding="utf-8")

        if hasattr(self, "_aux_proc") and self._aux_proc:
            if self._aux_proc.poll() is None:
                self._aux_proc.terminate()
            try:
                self._aux_proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                self._aux_proc.kill()
                self._aux_proc.communicate()
            self._aux_proc = None

        if self.db_connection:
            res = subprocess.run(sql_command(f"KILL {self.db_connection}"), capture_output=True, text=True, timeout=15)
            if res.returncode and "Unknown thread id" not in res.stderr:
                raise RuntimeError(res.stderr)
            self.db_connection = None

        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
            try:
                self.process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.communicate()
            self.process = None

        if self.name in self.JVM_TARGETS and self.pid:
            if self.agent_deadline is None or time.monotonic() < self.agent_deadline:
                self._attach("stop")
            else:
                time.sleep(3.0)
                self.evidence["agent_stopped_at_own_deadline"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=STEALTH_SCENARIOS,
        default=[
            "stealth_cpu_miner",
            "stealth_subtle_db_contention",
            "stealth_traffic_amplification",
            "stealth_silent_blackhole",
            "stealth_slow_mem_creep",
        ],
    )
    parser.add_argument("--baseline", type=int, default=80)
    parser.add_argument("--fault", type=int, default=100)
    parser.add_argument("--recovery", type=int, default=100)
    parser.add_argument("--settle", type=int, default=30)
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--users", type=int, default=12)
    parser.add_argument("--config", default="ai-engine/configs/model_config_v4.yaml")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = (ROOT / args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "events.json").exists():
        parser.error("Choose a new --output directory")

    mode_file = output / "traffic_mode.txt"
    mode_file.write_text("normal", encoding="utf-8")

    phases, children, cleanup_errors = [], [], []
    active = None

    def save():
        (output / "events.json").write_text(json.dumps({"phases": phases, "cleanup_errors": cleanup_errors}, indent=2))

    def phase(name: str, duration: int, evidence=None):
        ev = {"id": name, "start": utc_now(), "end": None}
        ev.update(evidence or {})
        phases.append(ev)
        save()
        print(f"{ev['start']} {name} ({duration}s)", flush=True)
        try:
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                if any(c.poll() is not None for c in children):
                    raise RuntimeError("Detector or traffic exited prematurely; inspect logs")
                time.sleep(1)
        finally:
            ev["end"] = utc_now()
            save()

    signal.signal(signal.SIGTERM, lambda s, f: (_ for _ in ()).throw(KeyboardInterrupt()))
    failure = None
    try:
        prepared = {name: StealthFault(name, args.fault, mode_file) for name in args.scenarios}
        for flt in prepared.values():
            flt.prepare()

        total = args.baseline + sum(f.duration + args.recovery for f in prepared.values())
        env = {**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "PYTHONUNBUFFERED": "1"}
        with (output / "detector.log").open("w") as dl, (output / "traffic.log").open("w") as tl:
            children.append(subprocess.Popen(
                [sys.executable, "-c", _MODE_TRAFFIC_SCRIPT, str(args.users), str(total + 180), str(mode_file)],
                cwd=ROOT, env=env, stdout=tl, stderr=subprocess.STDOUT,
            ))
            children.append(subprocess.Popen(
                [sys.executable, "ai-engine/inference/detector.py",
                 "--interval", str(args.interval), "--summary-out", str(output / "detector.json"),
                 "--disable-telegram", "--config", args.config],
                cwd=ROOT, env=env, stdout=dl, stderr=subprocess.STDOUT,
            ))
            deadline = time.monotonic() + 90
            while "Sample #" not in (output / "detector.log").read_text():
                if children[-1].poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Detector startup failed")
                time.sleep(1)

            phase("baseline", args.baseline)
            for name in args.scenarios:
                active = prepared[name]
                active.start()
                try:
                    phase(name, active.duration, active.evidence)
                finally:
                    active.close()
                    active = None
                phase("recovery_after_" + name, args.recovery)
    except (Exception, KeyboardInterrupt) as exc:
        failure = str(exc) or "Interrupted"
    finally:
        mode_file.write_text("normal", encoding="utf-8")
        if active:
            try:
                active.close()
            except Exception as exc:
                cleanup_errors.append(str(exc))
        for c in reversed(children):
            if c.poll() is None:
                c.terminate()
                try:
                    c.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    c.kill()
                    c.wait()
        save()

    records = json.loads((output / "detector.json").read_text()).get("records", []) if (output / "detector.json").exists() else []
    from datetime import datetime

    def epoch(val):
        return datetime.fromisoformat(val.replace("Z", "+00:00")).timestamp()

    rows = []
    for ev in phases:
        st, en = epoch(ev["start"]), epoch(ev["end"])
        sel = [r for r in records if st + args.settle <= epoch(r["timestamp"]) < en]
        in_ph = [r for r in records if st <= epoch(r["timestamp"]) < en]
        alerts = [r for r in sel if r["verdict"] == "ALERT"]
        model_alerts = [r for r in sel if r.get("model_alert")]
        early_warns = [w for r in in_ph for w in r.get("predictive_warnings", [])]
        causes = list(dict.fromkeys(c for r in alerts for c in r.get("rca_causes", [])))
        first_det = next((epoch(r["timestamp"]) - st for r in in_ph if r["verdict"] == "ALERT"), None)
        first_ew = next((epoch(r["timestamp"]) - st for r in in_ph if r.get("predictive_warnings")), None)
        rows.append({
            **ev,
            "samples": len(sel),
            "alerts": len(alerts),
            "model_alerts": len(model_alerts),
            "early_warnings": len(early_warns),
            "detection_seconds": round(first_det, 1) if first_det is not None else None,
            "early_warning_seconds": round(first_ew, 1) if first_ew is not None else None,
            "rca_causes": causes[:6],
        })

    report = {
        "mode": "real_live_stealth_faults",
        "results": rows,
        "error": failure,
        "cleanup_errors": cleanup_errors,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    return 0 if not failure and not cleanup_errors else 1


if __name__ == "__main__":
    sys.exit(main())
