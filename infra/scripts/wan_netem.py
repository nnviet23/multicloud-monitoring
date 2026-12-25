"""Temporary WAN latency/jitter/loss emulation wrapper using tc netem (0 MiB permanent RAM).

Runs an ephemeral netadmin container sharing the target container's network namespace
(default: k3d-hub-k3d-serverlb) and always removes the root qdisc on exit in `run` mode.
"""

from __future__ import annotations

import argparse
import re
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from typing import Any

DEFAULT_TARGET = "k3d-hub-k3d-serverlb"
DEFAULT_IFACE = "eth0"
DEFAULT_IMAGE = "nicolaka/netshoot:v0.13"

TARGET_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
IFACE_RE = re.compile(r"^[a-zA-Z0-9_.-]+$")

PROFILES: dict[str, dict[str, float]] = {
    "baseline": {"delay_ms": 0.0, "jitter_ms": 0.0, "loss_pct": 0.0},
    "regional-wan": {"delay_ms": 50.0, "jitter_ms": 5.0, "loss_pct": 0.2},
    "intercontinental-wan": {"delay_ms": 150.0, "jitter_ms": 10.0, "loss_pct": 1.0},
}


def _run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def validate_target(target: str) -> str:
    value = target.strip()
    if not TARGET_RE.match(value):
        raise ValueError(f"Invalid container target name: {target!r}")
    return value


def validate_iface(iface: str) -> str:
    value = iface.strip()
    if not IFACE_RE.match(value):
        raise ValueError(f"Invalid network interface name: {iface!r}")
    return value


def validate_image(image: str) -> str:
    value = image.strip()
    if not value or value.endswith(":latest") or any(ch.isspace() for ch in value):
        raise ValueError(f"Invalid or unpinned image tag (do not use :latest): {image!r}")
    return value


def validate_netem_params(delay_ms: float, jitter_ms: float, loss_pct: float) -> tuple[float, float, float]:
    if not (0.0 <= delay_ms <= 2000.0):
        raise ValueError(f"delay_ms must be between 0 and 2000 (got {delay_ms})")
    if not (0.0 <= jitter_ms <= 500.0):
        raise ValueError(f"jitter_ms must be between 0 and 500 (got {jitter_ms})")
    if not (0.0 <= loss_pct <= 20.0):
        raise ValueError(f"loss_pct must be between 0 and 20 (got {loss_pct})")
    return float(delay_ms), float(jitter_ms), float(loss_pct)


def resolve_profile_params(
    *,
    profile: str | None,
    delay_ms: float | None,
    jitter_ms: float | None,
    loss_pct: float | None,
) -> tuple[float, float, float]:
    if profile:
        if profile not in PROFILES:
            raise ValueError(f"Unknown profile {profile!r}; expected one of {sorted(PROFILES)}")
        base = PROFILES[profile]
        d = base["delay_ms"] if delay_ms is None else delay_ms
        j = base["jitter_ms"] if jitter_ms is None else jitter_ms
        l_pct = base["loss_pct"] if loss_pct is None else loss_pct
    else:
        d = 0.0 if delay_ms is None else delay_ms
        j = 0.0 if jitter_ms is None else jitter_ms
        l_pct = 0.0 if loss_pct is None else loss_pct
    return validate_netem_params(d, j, l_pct)


def _docker_tc_prefix(*, target: str, image: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        f"--net=container:{target}",
        "--cap-add=NET_ADMIN",
        image,
    ]


def build_apply_cmd(
    *,
    target: str,
    iface: str,
    image: str,
    delay_ms: float,
    jitter_ms: float,
    loss_pct: float,
) -> list[str]:
    safe_target = validate_target(target)
    safe_iface = validate_iface(iface)
    safe_image = validate_image(image)
    d, j, l_pct = validate_netem_params(delay_ms, jitter_ms, loss_pct)

    cmd = [*_docker_tc_prefix(target=safe_target, image=safe_image), "tc", "qdisc", "replace", "dev", safe_iface, "root", "netem"]
    if d > 0:
        cmd.extend(["delay", f"{d:g}ms"])
        if j > 0:
            cmd.extend([f"{j:g}ms", "distribution", "normal"])
    if l_pct > 0:
        cmd.extend(["loss", f"{l_pct:g}%"])
    return cmd


def build_clear_cmd(*, target: str, iface: str, image: str) -> list[str]:
    safe_target = validate_target(target)
    safe_iface = validate_iface(iface)
    safe_image = validate_image(image)
    return [*_docker_tc_prefix(target=safe_target, image=safe_image), "tc", "qdisc", "del", "dev", safe_iface, "root"]


def build_status_cmd(*, target: str, iface: str, image: str) -> list[str]:
    safe_target = validate_target(target)
    safe_iface = validate_iface(iface)
    safe_image = validate_image(image)
    return [*_docker_tc_prefix(target=safe_target, image=safe_image), "tc", "qdisc", "show", "dev", safe_iface]


def execute_cmd(
    cmd: list[str],
    *,
    dry_run: bool = False,
    run_cmd: Callable[[list[str]], subprocess.CompletedProcess[str]] = _run_cmd,
) -> subprocess.CompletedProcess[str]:
    if dry_run:
        print(f"[DRY-RUN] {' '.join(cmd)}")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
    return run_cmd(cmd)


def run_with_netem(
    *,
    target: str,
    iface: str,
    image: str,
    delay_ms: float,
    jitter_ms: float,
    loss_pct: float,
    child_cmd: list[str],
    dry_run: bool = False,
    run_cmd: Callable[[list[str]], subprocess.CompletedProcess[str]] = _run_cmd,
) -> int:
    if not child_cmd:
        raise ValueError("Subcommand 'run' requires a command to execute after '--'")

    apply_cmd = build_apply_cmd(
        target=target,
        iface=iface,
        image=image,
        delay_ms=delay_ms,
        jitter_ms=jitter_ms,
        loss_pct=loss_pct,
    )
    clear_cmd = build_clear_cmd(target=target, iface=iface, image=image)

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM)
    interrupted = False

    def _on_signal(signum: int, _frame: Any) -> None:
        nonlocal interrupted
        interrupted = True
        print(f"[wan_netem] Received signal {signum}; cleaning up qdisc...", file=sys.stderr)
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    try:
        res_apply = execute_cmd(apply_cmd, dry_run=dry_run, run_cmd=run_cmd)
        if res_apply.returncode != 0:
            raise RuntimeError(f"Failed to apply tc netem: {res_apply.stderr.strip()}")
        res_child = execute_cmd(child_cmd, dry_run=dry_run, run_cmd=run_cmd)
        return res_child.returncode
    finally:
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGTERM, prev_sigterm)
        # Always attempt to delete the root qdisc even on error or signal
        execute_cmd(clear_cmd, dry_run=dry_run, run_cmd=run_cmd)
        if interrupted:
            print("[wan_netem] Cleanup completed after signal.", file=sys.stderr)


def _add_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--target", default=DEFAULT_TARGET, help=f"Target container name (default: {DEFAULT_TARGET})")
    p.add_argument("--iface", default=DEFAULT_IFACE, help=f"Network interface inside target (default: {DEFAULT_IFACE})")
    p.add_argument("--image", default=DEFAULT_IMAGE, help=f"Pinned helper image with tc (default: {DEFAULT_IMAGE})")
    p.add_argument("--dry-run", action="store_true", help="Print commands without executing Docker")


def _add_netem_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--profile", choices=sorted(PROFILES), default=None, help="Named WAN profile preset")
    p.add_argument("--delay-ms", type=float, default=None, help="One-way delay in ms (0-2000)")
    p.add_argument("--jitter-ms", type=float, default=None, help="Jitter in ms (0-500)")
    p.add_argument("--loss-pct", type=float, default=None, help="Packet loss percentage (0-20)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ephemeral tc netem WAN latency emulation for k3d.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_apply = sub.add_parser("apply", help="Apply tc netem qdisc to target container")
    _add_common_args(p_apply)
    _add_netem_args(p_apply)

    p_clear = sub.add_parser("clear", help="Remove root tc qdisc from target container")
    _add_common_args(p_clear)

    p_status = sub.add_parser("status", help="Show current tc qdisc status on target container")
    _add_common_args(p_status)

    p_run = sub.add_parser("run", help="Apply netem, run command, and always clear qdisc on exit")
    _add_common_args(p_run)
    _add_netem_args(p_run)
    p_run.add_argument("child_cmd", nargs=argparse.REMAINDER, help="Command to run (prefix with '--')")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.subcommand == "apply":
            d, j, l_pct = resolve_profile_params(
                profile=args.profile, delay_ms=args.delay_ms, jitter_ms=args.jitter_ms, loss_pct=args.loss_pct
            )
            cmd = build_apply_cmd(target=args.target, iface=args.iface, image=args.image, delay_ms=d, jitter_ms=j, loss_pct=l_pct)
            return execute_cmd(cmd, dry_run=args.dry_run).returncode
        if args.subcommand == "clear":
            cmd = build_clear_cmd(target=args.target, iface=args.iface, image=args.image)
            return execute_cmd(cmd, dry_run=args.dry_run).returncode
        if args.subcommand == "status":
            cmd = build_status_cmd(target=args.target, iface=args.iface, image=args.image)
            return execute_cmd(cmd, dry_run=args.dry_run).returncode
        if args.subcommand == "run":
            d, j, l_pct = resolve_profile_params(
                profile=args.profile, delay_ms=args.delay_ms, jitter_ms=args.jitter_ms, loss_pct=args.loss_pct
            )
            child = list(args.child_cmd)
            if child and child[0] == "--":
                child = child[1:]
            return run_with_netem(
                target=args.target,
                iface=args.iface,
                image=args.image,
                delay_ms=d,
                jitter_ms=j,
                loss_pct=l_pct,
                child_cmd=child,
                dry_run=args.dry_run,
            )
        return 1
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
