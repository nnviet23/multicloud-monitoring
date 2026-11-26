#!/usr/bin/env python3
"""
Randomised, persona-based TeaStore user load for false-positive testing of the AI detector.

Unlike traffic_generator.py (one browse-only behaviour, fixed seed 1337 in erratic mode), this
generator mixes user personas the detector never saw in training and changes the load shape at
random intervals. It never injects faults: any detector ALERT has to be judged against the real
user experience, which this script records every 10 s (--stats-out, JSON lines).

Personas
    browser  home / category / product pages, human think time (log-normal, median ~2 s)
    buyer    login -> browse -> add 1-4 items -> cart -> checkout -> confirm order -> logout
             (writes orders to MySQL on the data spoke; absent from the training data)
    clicker  impatient user, 0.1-0.5 s between clicks, deep category pages
    bot      crawler without cookies, product pages back to back (0.05-0.2 s)

    abandoner      login -> add 3-8 items -> look at the cart -> leave without checkout or logout
    window_shopper slow, deep category paging (image-heavy pages), never logs in
    returning      login -> profile (order history) -> one product -> logout

Profiles (--profile), each phase 1/4 of --duration
    default  mixed (10-40 users, all classic personas) | buyers (10-35, mostly buyers)
             | bot_flash (15-30 plus flash crowds up to --max-users) | night (1-5)
    workday  held-out profile, never used for training: morning_ramp (ramp 2 -> 60 % of
             max with noise) | login_storm (bursts where most users log in at once)
             | sale (abandoners and buyers, 20-50 % above the base) | image_heavy
             (window shoppers and bots on category/product pages)

The same --seed reproduces the same load curve and persona choices (request timing still
depends on the system under test).

Usage
    python3 tests/locust/random_users.py --duration 3600 --max-users 60 --seed 20261127 \
        --stats-out experiments/raw/<id>/workload/random_users_stats.jsonl
"""

import argparse
import http.cookiejar
import json
import math
import random
import signal
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

STOP = threading.Event()

PROFILES = {
    "default": ["mixed", "buyers", "bot_flash", "night"],
    "workday": ["morning_ramp", "login_storm", "sale", "image_heavy"],
}
PERSONA_WEIGHTS = {
    "mixed":     {"browser": 0.55, "buyer": 0.20, "clicker": 0.20, "bot": 0.05},
    "buyers":    {"browser": 0.20, "buyer": 0.70, "clicker": 0.10, "bot": 0.00},
    "bot_flash": {"browser": 0.40, "buyer": 0.10, "clicker": 0.20, "bot": 0.30},
    "night":     {"browser": 0.70, "buyer": 0.30, "clicker": 0.00, "bot": 0.00},
    "morning_ramp": {"browser": 0.45, "returning": 0.25, "window_shopper": 0.20, "buyer": 0.10},
    "login_storm":  {"returning": 0.45, "buyer": 0.30, "abandoner": 0.15, "browser": 0.10},
    "sale":         {"abandoner": 0.35, "buyer": 0.30, "clicker": 0.20, "browser": 0.15},
    "image_heavy":  {"window_shopper": 0.50, "bot": 0.20, "browser": 0.20, "clicker": 0.10},
}
PRODUCT_IDS = range(7, 107)
CATEGORY_IDS = [2, 3, 4, 5, 6]
TEASTORE_USERS = 90  # TeaStore's DB generator creates user1..user90 with password "password" by default


def handle_signal(sig, frame):
    print("\n[random-users] stop requested", flush=True)
    STOP.set()


class LoadCurve:
    """Target concurrent users over time. Deterministic for a given seed."""

    def __init__(self, duration, max_users, seed, profile="default"):
        self.duration = duration
        self.max_users = max_users
        self.seed = seed
        self.phases = PROFILES[profile]
        self._segments = self._build()

    def phase(self, elapsed):
        idx = min(3, int(elapsed / (self.duration / 4.0)))
        return self.phases[idx]

    def _build(self):
        """Pre-computes (start, end, users) segments of random length 10-60 s."""
        rng = random.Random(self.seed)
        segments, t = [], 0.0
        while t < self.duration:
            length = rng.uniform(10, 60)
            ph = self.phase(t)
            if ph == "mixed":
                users = rng.randint(10, 40)
            elif ph == "buyers":
                users = rng.randint(10, 35)
            elif ph == "bot_flash":
                # 30 % of segments are a flash crowd, the rest a moderate base
                users = rng.randint(int(self.max_users * 0.83), self.max_users) if rng.random() < 0.30 else rng.randint(15, 30)
                if users > 30:
                    length = rng.uniform(20, 90)
            elif ph == "night":
                users = rng.randint(1, 5)
            elif ph == "morning_ramp":
                frac = (t % (self.duration / 4.0)) / (self.duration / 4.0)
                users = max(1, int(round(2 + frac * (0.6 * self.max_users - 2) + rng.gauss(0, 3))))
            elif ph == "login_storm":
                # short storms where most of the pool starts a login session together
                if rng.random() < 0.35:
                    users, length = rng.randint(int(self.max_users * 0.6), self.max_users), rng.uniform(10, 30)
                else:
                    users = rng.randint(5, 15)
            elif ph == "sale":
                users = rng.randint(20, max(21, int(self.max_users * 0.75)))
            else:  # image_heavy
                users = rng.randint(15, max(16, int(self.max_users * 0.6)))
            segments.append((t, t + length, min(users, self.max_users)))
            t += length
        return segments

    def target(self, elapsed):
        for start, end, users in self._segments:
            if start <= elapsed < end:
                return users
        return self._segments[-1][2]


class WindowStats:
    """Thread-safe request statistics for the current 10 s window."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()
        self.total = 0
        self.total_errors = 0

    def reset(self):
        self.latencies_ms = []
        self.errors = 0
        self.by_persona = {}
        self.by_status = {}

    def record(self, persona, status, latency_ms):
        ok = 200 <= status < 400
        with self.lock:
            self.latencies_ms.append(latency_ms)
            self.by_persona[persona] = self.by_persona.get(persona, 0) + 1
            self.by_status[str(status)] = self.by_status.get(str(status), 0) + 1
            self.total += 1
            if not ok:
                self.errors += 1
                self.total_errors += 1

    def snapshot_and_reset(self):
        with self.lock:
            snap = (self.latencies_ms, self.errors, self.by_persona, self.by_status)
            self.reset()
        return snap


def percentile(values, q):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(math.ceil(q * len(s))) - 1))
    return s[k]


class Session:
    """One simulated user session with its own cookie jar (TeaStore keeps login and cart in a cookie)."""

    def __init__(self, base_url, persona, stats, rng):
        self.base = base_url.rstrip("/")
        self.persona = persona
        self.stats = stats
        self.rng = rng
        handlers = [] if persona == "bot" else [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
        self.opener = urllib.request.build_opener(*handlers)

    def call(self, path, params=None, method="GET"):
        url = f"{self.base}{path}"
        data = None
        if params:
            encoded = urllib.parse.urlencode(params)
            if method == "GET":
                url = f"{url}?{encoded}"
            else:
                data = encoded.encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("User-Agent", f"TeaStore-RandomUsers/1.0 ({self.persona})")
        t0 = time.perf_counter()
        try:
            with self.opener.open(req, timeout=10) as resp:
                resp.read()
                status = resp.status
        except urllib.error.HTTPError as e:
            status = e.code
        except Exception:
            status = 0  # timeout / connection error
        self.stats.record(self.persona, status, (time.perf_counter() - t0) * 1000.0)
        return status

    def think(self):
        r = self.rng
        if self.persona == "bot":
            pause = r.uniform(0.05, 0.2)
        elif self.persona == "window_shopper":
            pause = min(15.0, max(1.0, r.lognormvariate(math.log(4.0), 0.5)))
        elif self.persona == "clicker":
            pause = r.uniform(0.1, 0.5)
        else:
            pause = min(8.0, max(0.5, r.lognormvariate(math.log(2.0), 0.6)))
        STOP.wait(pause)

    def browse_once(self):
        r = self.rng
        action = r.choices(["home", "category", "product"], weights=[0.2, 0.4, 0.4])[0]
        if action == "home":
            self.call("/")
        elif action == "category":
            deep = 5 if self.persona == "clicker" else 3
            self.call("/category", {"category": r.choice(CATEGORY_IDS), "page": r.randint(1, deep)})
        else:
            self.call("/product", {"id": r.choice(PRODUCT_IDS)})

    def run(self, keep_going):
        r = self.rng
        if self.persona == "bot":
            pid = r.choice(PRODUCT_IDS)
            for _ in range(r.randint(30, 120)):
                if not keep_going():
                    return
                self.call("/product", {"id": pid})
                pid = 7 + (pid - 7 + 1) % 100
                if r.random() < 0.05:
                    self.call("/status")
                self.think()
            return

        if self.persona in ("abandoner", "returning"):
            self.call("/login")
            self.call("/loginAction", {"username": f"user{r.randint(1, TEASTORE_USERS)}",
                                       "password": "password", "signin": "Sign in"}, method="POST")
            if self.persona == "returning":
                self.think()
                self.call("/profile")
                self.think()
                self.call("/product", {"id": r.choice(PRODUCT_IDS)})
                self.call("/loginAction", {"logout": ""}, method="POST")
                return
            for _ in range(r.randint(3, 8)):
                if not keep_going():
                    return
                self.call("/product", {"id": r.choice(PRODUCT_IDS)})
                self.call("/cartAction", {"addToCart": "", "productid": r.choice(PRODUCT_IDS)}, method="POST")
                self.think()
            self.call("/cart")
            return  # leaves: no checkout, no logout (session simply expires)

        if self.persona == "window_shopper":
            cat = r.choice(CATEGORY_IDS)
            for page in range(1, r.randint(3, 10) + 1):
                if not keep_going():
                    return
                self.call("/category", {"category": cat, "page": page})
                self.think()
            return

        if self.persona == "buyer":
            self.call("/login")
            self.call("/loginAction", {"username": f"user{r.randint(1, TEASTORE_USERS)}",
                                       "password": "password", "signin": "Sign in"}, method="POST")
            for _ in range(r.randint(1, 4)):
                if not keep_going():
                    break
                self.browse_once()
                self.think()
                self.call("/cartAction", {"addToCart": "", "productid": r.choice(PRODUCT_IDS)}, method="POST")
                self.think()
            if keep_going():
                self.call("/cart")
                self.think()
                self.call("/cartAction", {"proceedtoCheckout": ""}, method="POST")
                self.call("/order")
                self.think()
                # Benchmark form values only: TeaStore stores them as an order, nothing is charged.
                self.call("/cartAction", {"confirm": "Confirm", "firstname": "Test", "lastname": "User",
                                          "address1": "1 Lab Street", "address2": "Hanoi", "cardtype": "volvo",
                                          "cardnumber": "0000000000000000", "expirydate": "12/2030"}, method="POST")
                if r.random() < 0.5:
                    self.call("/profile")
            self.call("/loginAction", {"logout": ""}, method="POST")
            return

        for _ in range(r.randint(5, 40)):  # browser, clicker
            if not keep_going():
                return
            self.browse_once()
            if r.random() < 0.08:
                self.call("/cartAction", {"addToCart": "", "productid": r.choice(PRODUCT_IDS)}, method="POST")
            self.think()


def worker(user_id, args, curve, stats, start):
    rng = random.Random(args.seed * 1000 + user_id)
    end = start + args.duration
    while not STOP.is_set() and time.time() < end:
        elapsed = time.time() - start
        if user_id >= curve.target(elapsed):
            STOP.wait(1.0)
            continue
        weights = PERSONA_WEIGHTS[curve.phase(elapsed)]
        persona = rng.choices(list(weights), weights=list(weights.values()))[0]

        def keep_going(uid=user_id):
            now = time.time() - start
            return not STOP.is_set() and now < args.duration and uid < curve.target(now)

        Session(args.url, persona, stats, rng).run(keep_going)


def main():
    parser = argparse.ArgumentParser(description="Randomised persona-based TeaStore load (no fault injection)")
    parser.add_argument("--url", default="http://localhost:8080/tools.descartes.teastore.webui")
    parser.add_argument("--duration", type=int, default=3600, help="Seconds; split into 4 equal phases")
    parser.add_argument("--max-users", type=int, default=60, help="Thread pool size and flash-crowd ceiling")
    parser.add_argument("--seed", type=int, default=20261127)
    parser.add_argument("--stats-out", default="", help="JSON-lines file, one record per 10 s window")
    parser.add_argument("--profile", choices=sorted(PROFILES), default="default",
                        help="Phase set: default (training/FP runs) or workday (held-out)")
    parser.add_argument("--print-curve", action="store_true", help="Print the planned load curve and exit")
    args = parser.parse_args()

    curve = LoadCurve(args.duration, args.max_users, args.seed, args.profile)
    if args.print_curve:
        for s, e, u in curve._segments:
            print(json.dumps({"start_s": round(s, 1), "end_s": round(e, 1), "users": u, "phase": curve.phase(s)}))
        return

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    stats = WindowStats()
    out = open(args.stats_out, "a", encoding="utf-8") if args.stats_out else None
    print(f"[random-users] url={args.url} duration={args.duration}s max_users={args.max_users} seed={args.seed} "
          f"profile={args.profile}", flush=True)

    start = time.time()
    with ThreadPoolExecutor(max_workers=args.max_users) as pool:
        for i in range(args.max_users):
            pool.submit(worker, i, args, curve, stats, start)
        try:
            while not STOP.is_set() and time.time() < start + args.duration:
                STOP.wait(10)
                elapsed = time.time() - start
                lat, errors, personas, statuses = stats.snapshot_and_reset()
                rec = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "elapsed_s": round(elapsed, 1),
                    "phase": curve.phase(min(elapsed, args.duration - 1)),
                    "target_users": curve.target(elapsed),
                    "requests": len(lat),
                    "rps": round(len(lat) / 10.0, 2),
                    "errors": errors,
                    "error_rate": round(errors / len(lat), 4) if lat else None,
                    "p50_ms": round(percentile(lat, 0.50), 1) if lat else None,
                    "p95_ms": round(percentile(lat, 0.95), 1) if lat else None,
                    "max_ms": round(max(lat), 1) if lat else None,
                    "by_persona": personas,
                    "by_status": statuses,
                }
                print(f"[{rec['elapsed_s']:7.1f}s {rec['phase']:9s}] users={rec['target_users']:2d} "
                      f"rps={rec['rps']:5.1f} err={errors:3d} p95={rec['p95_ms']} ms", flush=True)
                if out:
                    out.write(json.dumps(rec) + "\n")
                    out.flush()
        finally:
            STOP.set()
    if out:
        out.close()
    print(f"[random-users] done: {stats.total} requests, {stats.total_errors} errors", flush=True)


if __name__ == "__main__":
    main()
