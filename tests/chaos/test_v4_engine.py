#!/usr/bin/env python3.12
"""
Comprehensive Unit & Integration Tests for MC-CausalGraph-AIOps V4.

Verifies every architectural guarantee of AI Engine V4:
  1. MC-STGAT Zero-Leakage Structural Equilibrium Invariant & Variable-N / Permutation Equivariance
  2. Hierarchical Split Conformal + EVT-GPD p-value monotonicity, FPR control & JSON round-trip
  3. Incident-Gated Adaptive Conformal / Page-Hinkley Drift Monitor (never learns faults!)
  4. Proactive Health Forecaster: healthy JVM sawtooth immunity vs real leak early warning
  5. Online Drain Log Template Miner + Anti-Self-Poisoning + Silent Log-Only Fault Detection
  6. Multimodal Graph-Causal RCA: cascading symptom disambiguation & prototype fault classification
  7. Incident Memory Bank cosine retrieval & Grounded Runbook RAG Advisor
  8. End-to-End V4 Runtime Engine + Prometheus metrics + HTML-escaped Telegram Intelligence Brief
"""

import json
import os
import sys
import unittest

import numpy as np
import torch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
AI_ENGINE_ROOT = os.path.join(REPO_ROOT, "ai-engine")
if AI_ENGINE_ROOT not in sys.path:
    sys.path.insert(0, AI_ENGINE_ROOT)

from inference.detector import format_prometheus_metrics, format_telegram_alert  # noqa: E402
from inference.v4_engine import MultiCloudAIOpsV4Engine  # noqa: E402
from models.causal_rca import MultimodalCausalRCAEngine, build_call_graph, causal_graph_pagerank  # noqa: E402
from models.conformal_evt import (  # noqa: E402
    AdaptiveConformalDriftMonitor,
    ConformalEVTCalibrator,
    ConformalMartingaleMonitor,
)
from models.incident_memory import IncidentMemoryBank  # noqa: E402
from models.log_intelligence import LogAnomalyAnalyzer, StreamingDrainParser  # noqa: E402
from models.predictive_health import ProactiveHealthForecaster  # noqa: E402
from models.remediation import RunbookRAGAdvisor, synthesize_incident_brief  # noqa: E402
from models.stgat_predictor import (  # noqa: E402
    GraphTrafficConservationModel,
    MultiCloudSTGAT,
    build_topology_adjacency,
    compute_stgat_directional_scores,
)

FEATURES = [
    "qps", "server_latency_p95", "client_latency_p95", "error_rate_5xx",
    "max_pod_cpu_pct", "max_pod_ram_pct", "ram_floor_2m_pct", "gc_pause_rate",
]


class MCSTGATArchitectureTests(unittest.TestCase):
    def test_structural_equilibrium_zero_self_health_leakage(self):
        """Perturbing entity 0's error_rate_5xx to +10 must change entity 0's eq_head prediction by 0."""
        torch.manual_seed(0)
        model = MultiCloudSTGAT(input_dim=8, hidden_dim=32, num_heads=4).eval()
        entities = [f"aws:svc-{i}" for i in range(6)]
        adj = torch.from_numpy(build_topology_adjacency(entities, use_service_prior=False))

        x_base = torch.zeros(1, 6, 12, 8)
        x_fault = x_base.clone()
        x_fault[0, 0, :, 3] = 10.0  # extreme error_rate_5xx on entity 0
        x_fault[0, 0, :, 4] = 8.0   # extreme CPU on entity 0

        with torch.no_grad():
            o1 = model(x_base, adj=adj)
            o2 = model(x_fault, adj=adj)
            max_diff = float((o1["mu_eq"][0, 0] - o2["mu_eq"][0, 0]).abs().max().item())
        self.assertLess(max_diff, 1e-6, f"Structural equilibrium leaked self-health features: {max_diff}")

    def test_variable_entity_count_and_permutation_equivariance(self):
        """MC-STGAT handles dynamic N=1..9 entities zero-shot and is permutation-equivariant."""
        torch.manual_seed(1)
        model = MultiCloudSTGAT(input_dim=8, hidden_dim=32, num_heads=4).eval()
        for n_ent in (1, 3, 6, 9):
            x = torch.randn(n_ent, 12, 8)
            out = compute_stgat_directional_scores(model, x, FEATURES)
            self.assertEqual(out["entity_scores"].shape, (n_ent,))
            self.assertEqual(out["counterfactual_attr"].shape, (n_ent, 8))
            self.assertTrue(np.all(np.isfinite(out["entity_scores"])))

        # Permutation equivariance check on N=5
        x5 = torch.randn(5, 12, 8)
        perm = [3, 0, 4, 1, 2]
        out_orig = compute_stgat_directional_scores(model, x5, FEATURES)
        out_perm = compute_stgat_directional_scores(model, x5[perm], FEATURES)
        np.testing.assert_allclose(out_orig["entity_scores"][perm], out_perm["entity_scores"], atol=1e-4)

    def test_peer_traffic_conservation_head_zero_self_qps_leakage(self):
        """Perturbing entity 0's own QPS to +8 must change entity 0's `mu_cons` by 0 (strictly self-free)."""
        torch.manual_seed(2)
        model = MultiCloudSTGAT(input_dim=8, hidden_dim=32, num_heads=4).eval()
        entities = [f"aws:svc-{i}" for i in range(6)]
        adj = torch.from_numpy(build_topology_adjacency(entities, use_service_prior=False))

        x_base = torch.zeros(1, 6, 12, 8)
        x_fault = x_base.clone()
        x_fault[0, 0, :, 0] = 8.0  # extreme self QPS surge on entity 0
        x_fault[0, 0, :, 4] = 5.0  # extreme self CPU on entity 0

        with torch.no_grad():
            o1 = model(x_base, adj=adj)
            o2 = model(x_fault, adj=adj)
            diff = float(abs(o1["mu_cons"][0, 0].item() - o2["mu_cons"][0, 0].item()))
        self.assertLess(diff, 1e-6, f"Peer conservation head leaked self features: {diff}")

    def test_qps_aware_cpu_gating_does_not_blind_stealth_low_qps_cpu_contention(self):
        """Moderate CPU burn (z=2.6 < 3.0) at calm QPS must NOT be crushed by response-healthy damping,
        whereas identical moderate CPU during a high-QPS flash crowd (qps_z=+2.0) IS damped."""
        from models.stgat_predictor import _apply_directional_gating

        res = torch.zeros(1, 2, 8)
        res[0, :, 4] = 4.5  # strong CPU equilibrium residual on both entities
        x_curr = torch.zeros(1, 2, 8)
        x_curr[0, 0, 0] = -0.5  # entity 0: calm/low QPS -> stealth CPU miner!
        x_curr[0, 0, 4] = 2.6   # moderate CPU z < 3.0
        x_curr[0, 1, 0] = 2.0   # entity 1: high QPS flash crowd!
        x_curr[0, 1, 4] = 2.6   # same moderate CPU z < 3.0
        healthy = torch.tensor([[True, True]])

        gated = _apply_directional_gating(res, x_curr, FEATURES, response_healthy_mask=healthy)
        self.assertAlmostEqual(float(gated[0, 0, 4]), 4.5, places=4)
        self.assertLess(float(gated[0, 1, 4]), 2.0)

        # Cold-boot QPS ramp (pod recovering from QPS=0 -> ramp up) damps moderate JIT warmup CPU (z=3.3 < 4.0)
        x_boot = x_curr.clone()
        x_boot[0, 0, 4] = 3.3
        x_boot[0, 1, 0] = -1.2  # ramping up from -2.99
        x_boot[0, 1, 4] = 3.3
        cold_ramp = torch.tensor([[False, True]])
        gated_boot = _apply_directional_gating(
            res, x_boot, FEATURES, response_healthy_mask=healthy, qps_cold_boot_ramp=cold_ramp
        )
        self.assertAlmostEqual(float(gated_boot[0, 0, 4]), 4.5, places=4)
        self.assertLess(float(gated_boot[0, 1, 4]), 2.0)


class ConformalEVTAndDriftTests(unittest.TestCase):
    def test_conformal_evt_monotonicity_and_roundtrip_consistency(self):
        rng = np.random.default_rng(7)
        scores = rng.gamma(shape=2.0, scale=0.35, size=1200)
        eids = ["aws:teastore-webui"] * 600 + ["azure:teastore-persistence"] * 600
        cal = ConformalEVTCalibrator.fit(scores, entity_ids=eids, alpha=0.005)
        tau = cal.threshold("aws:teastore-webui")

        # Empirical held-out FPR must respect alpha bound closely
        test_scores = rng.gamma(shape=2.0, scale=0.35, size=4000)
        emp_fpr = float(np.mean(test_scores > tau))
        self.assertLess(emp_fpr, 0.015)

        # JSON round-trip must preserve BOTH p-values AND exact thresholds (<1e-4 drift!)
        # Regression test for downsampled-quantile threshold drift (5.5315 -> 4.9547)!
        cal_loaded = ConformalEVTCalibrator.from_dict(json.loads(json.dumps(cal.to_dict())))
        self.assertAlmostEqual(cal.threshold(), cal_loaded.threshold(), places=4)
        self.assertAlmostEqual(cal.threshold("aws:teastore-webui"), cal_loaded.threshold("aws:teastore-webui"), places=4)
        self.assertAlmostEqual(
            cal.threshold("azure:teastore-persistence"),
            cal_loaded.threshold("azure:teastore-persistence"),
            places=4,
        )
        s_norm = cal_loaded.score_entity(0.4, "aws:teastore-webui")
        s_above = cal_loaded.score_entity(tau + 1.0, "aws:teastore-webui")
        s_extreme = cal_loaded.score_entity(tau + 5.0, "aws:teastore-webui")
        self.assertGreater(s_norm["conformal_p_value"], 0.1)
        self.assertLess(s_above["conformal_p_value"], 0.02)
        self.assertLess(s_extreme["conformal_p_value"], s_above["conformal_p_value"])
        self.assertTrue(s_above["breached"])
        self.assertFalse(s_norm["breached"])

    def test_drift_monitor_freezes_during_incidents(self):
        mon = AdaptiveConformalDriftMonitor(target_alpha=0.005, ph_lambda=5.0, min_healthy_samples=10)
        for _ in range(15):
            r = mon.update("aws:teastore-webui", score=0.4, conformal_p=0.5, qps_z=0.1, incident_active=False, response_healthy=True)
        n_before = r["healthy_samples_seen"]
        # Inject active incident with huge scores: healthy counter & drift must remain frozen!
        for _ in range(20):
            r_inc = mon.update("aws:teastore-webui", score=9.5, conformal_p=1e-5, qps_z=0.1, incident_active=True, response_healthy=False)
        self.assertEqual(r_inc["healthy_samples_seen"], n_before)
        self.assertFalse(r_inc["drift_detected"])

    def test_conformal_martingale_ignores_transient_blip_but_catches_persistent_subtle_shift(self):
        """Vovk-Fedorova Conformal Martingale must reject 2-tick glitches and recover immediately,
        yet trigger on sustained moderate p-values (p=0.012, below single-step alpha=0.003!)."""
        mon = ConformalMartingaleMonitor(log_threshold=4.5, min_consecutive=4, min_score_floor=1.8)
        # 1. Transient 2-tick severe blip followed by healthy tick -> must NOT fire and must clear!
        for p_blip in (0.0002, 0.0002):
            r = mon.update("azure:teastore-persistence", score=5.5, conformal_p=p_blip)
            self.assertFalse(r["subtle_shift_detected"])
        r_rec = mon.update("azure:teastore-persistence", score=0.4, conformal_p=0.55)
        self.assertFalse(r_rec["subtle_shift_detected"])
        self.assertEqual(r_rec["consec_elevated"], 0)

        # 2. Persistent subtle below-SLO shift (score=2.9, p=0.012 for 6 ticks) -> MUST trigger!
        fired = False
        for _ in range(7):
            r = mon.update("azure:teastore-persistence", score=2.9, conformal_p=0.012)
            if r["subtle_shift_detected"]:
                fired = True
                break
        self.assertTrue(fired, f"Conformal martingale failed to detect persistent subtle shift: {r}")

        # 3. Single healthy recovery tick immediately clears alert
        r_after = mon.update("azure:teastore-persistence", score=0.35, conformal_p=0.60)
        self.assertFalse(r_after["subtle_shift_detected"])

        # 4. Regression test (from live stealth_subtle_db_contention run03):
        #    A single jitter spike (3.3 -> 4.6 -> 2.95) during an active subtle fault must NOT
        #    wipe out martingale wealth, whereas a true 2-step monotonic collapse (9.0 -> 4.5 -> 2.8) MUST clear!
        mon.reset()
        jitter_seq = [(3.1, 0.012), (3.3, 0.011), (3.8, 0.008), (4.6, 0.005), (2.95, 0.013), (3.0, 0.012)]
        triggered_jitter = False
        for sc, pv in jitter_seq:
            rj = mon.update("azure:teastore-persistence", score=sc, conformal_p=pv)
            if rj["subtle_shift_detected"]:
                triggered_jitter = True
        self.assertTrue(triggered_jitter, f"Single jitter tick wiped out subtle martingale wealth: {rj}")

        # True 2-step monotonic recovery collapse (including linear 1m-rate ~11-15%/tick decay:
        # 6.96 -> 6.61 -> 5.85 -> 4.70!) must clear martingale!
        mon.reset()
        for sc, pv in [(7.0, 0.001), (7.0, 0.001), (6.96, 0.001), (6.61, 0.002), (5.85, 0.004), (4.70, 0.007)]:
            rc = mon.update("aws:teastore-recommender", score=sc, conformal_p=pv)
        self.assertFalse(rc["subtle_shift_detected"], f"Linear rate([1m]) recovery decay failed to clear martingale: {rc}")

        # Regression test (from live Run 4 stealth_subtle_db_contention):
        # A single transient high tick (8.41 >= 6.5) during an ongoing subtle plateau (3.2)
        # must NEVER permanently latch `peak_score` and lock out subsequent detection!
        mon.reset()
        plateau_after_spike = [
            (3.1, 0.012), (3.3, 0.011), (8.41, 0.0005),
            (3.14, 0.012), (3.33, 0.010), (3.16, 0.012), (3.34, 0.010), (3.20, 0.011), (3.25, 0.011),
        ]
        re_triggered = False
        for step_i, (sc, pv) in enumerate(plateau_after_spike):
            rp = mon.update("azure:teastore-persistence", score=sc, conformal_p=pv)
            if step_i >= 5 and rp["subtle_shift_detected"]:
                re_triggered = True
        self.assertTrue(re_triggered, f"Sticky peak_score locked out martingale on persistent subtle plateau: {rp}")

    def test_stealth_cpu_does_not_misattribute_to_wan_and_blackhole_catches_moderate_qps(self):
        """Regression tests from live Run 3 stealth campaign:
        1. Local stealth CPU contention (34.2% CPU, z=+2.7) must not trigger inferred WAN delay
           when outbound client_p95 briefly hits 85ms.
        2. Asymmetric blackhole catches 95% QPS collapse (1.78 -> 0.09 QPS, -4.2z) when peers active."""
        rca = MultimodalCausalRCAEngine()
        ent_cpu = {
            "aws:teastore-recommender": {
                "stgat_score": 4.2,
                "z_vec": np.array([0.0, 0.0, 2.3, 0.0, 2.7, 0.0, 0.0, 0.0]),
                "raw": {
                    "server_latency_p95": 0.005,
                    "client_latency_p95": 0.085,
                    "max_pod_cpu_pct": 34.2,
                    "gc_pause_rate": 0.005,
                },
                "counterfactual_attr": np.array([0.0, 0.0, 0.45, 0.0, 0.52, 0.0, 0.0, 0.0]),
            },
            "aws:teastore-webui": {
                "stgat_score": 0.1,
                "z_vec": np.zeros(8),
                "raw": {"server_latency_p95": 0.45, "max_pod_cpu_pct": 5.0},
                "counterfactual_attr": np.zeros(8),
            },
        }
        res_cpu = rca.localize(ent_cpu, FEATURES, trace_summary={"wan_links": {}})
        self.assertEqual(res_cpu["root_cause_entity"], "aws:teastore-recommender")
        self.assertNotEqual(res_cpu["fault_type"], "CROSS_CLOUD_WAN_DELAY")
        self.assertEqual(res_cpu["fault_type"], "SERVICE_CPU_BOTTLENECK")

        # 3. Regression test from live Run 4 stealth_silent_blackhole:
        #    Traffic blackhole on `aws:teastore-recommender` must NOT diffuse PageRank mass
        #    downstream to healthy `azure:teastore-persistence`!
        ent_bh = {
            "aws:teastore-recommender": {
                "stgat_score": 0.15, "z_vec": np.zeros(8),
                "raw": {"qps": 0.09, "server_latency_p95": 0.005, "max_pod_cpu_pct": 1.2},
                "counterfactual_attr": np.zeros(8),
            },
            "azure:teastore-persistence": {
                "stgat_score": 0.40, "z_vec": np.array([0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.7, 0.0]),
                "raw": {"qps": 18.0, "server_latency_p95": 0.005, "ram_floor_2m_pct": 48.0},
                "counterfactual_attr": np.array([0, 0, 0, 0, 0, 0.5, 0.5, 0]),
            },
            "aws:teastore-webui": {
                "stgat_score": 0.10, "z_vec": np.zeros(8),
                "raw": {"qps": 5.5, "server_latency_p95": 0.45},
                "counterfactual_attr": np.zeros(8),
            },
        }
        tc_bh = {
            "aws:teastore-recommender": {
                "coupled": True, "observed_qps": 0.09, "expected_qps": 1.9,
                "signed_z": -4.25, "abs_z": 4.25, "threshold_z": 4.6,
                "direction": "BLACKHOLE", "breached": True, "peer_median_qps": 7.5,
            }
        }
        res_bh = rca.localize(ent_bh, FEATURES, trace_summary={}, traffic_conservation_map=tc_bh)
        self.assertEqual(res_bh["root_cause_entity"], "aws:teastore-recommender")
        self.assertEqual(res_bh["fault_type"], "SILENT_TRAFFIC_BLACKHOLE")
        self.assertTrue(any("SILENT_TRAFFIC_BLACKHOLE" in c for c in res_bh["causes"]))

    def test_graph_traffic_conservation_detects_amplification_blackhole_and_exonerates_peers(self):
        """Cloud-invariant multi-peer traffic conservation catches amplification & silent blackhole
        without blaming innocent neighbors and automatically exempts uncoupled heartbeat nodes."""
        import pandas as pd

        rng = np.random.default_rng(42)
        rows = []
        for t in range(120):
            base_q = float(np.exp(rng.uniform(1.2, 4.5)))
            q_map = {
                "teastore-webui": base_q * rng.uniform(0.95, 1.05),
                "teastore-auth": base_q * 0.9 * rng.uniform(0.95, 1.05),
                "teastore-image": base_q * 1.4 * rng.uniform(0.95, 1.05),
                "teastore-recommender": base_q * 0.7 * rng.uniform(0.95, 1.05),
                "teastore-persistence": base_q * 2.2 * rng.uniform(0.95, 1.05),
                "teastore-registry": 5.0 + rng.normal(0.0, 0.3),  # uncoupled heartbeat node!
            }
            for svc, q in q_map.items():
                rows.append({"source_run": "r1", "timestamp": float(t * 10), "service_name": svc, "qps": max(0.0, q)})
        df = pd.DataFrame(rows)
        model = GraphTrafficConservationModel.fit_from_dataframes(df.iloc[:600], val_df=df.iloc[600:])
        self.assertFalse(model.service_models["teastore-registry"]["coupled"])
        self.assertTrue(model.service_models["teastore-persistence"]["coupled"])
        self.assertTrue(model.service_models["teastore-recommender"]["coupled"])

        # 1. Healthy flash crowd (all coupled services 5x together) -> 0 breaches!
        flash = {
            "aws:teastore-webui": {"qps": 150.0},
            "aws:teastore-auth": {"qps": 135.0},
            "aws:teastore-image": {"qps": 210.0},
            "aws:teastore-recommender": {"qps": 105.0},
            "azure:teastore-persistence": {"qps": 330.0},
            "aws:teastore-registry": {"qps": 5.0},
        }
        res_flash = model.score_cycle(flash)
        self.assertFalse(any(v["breached"] for v in res_flash.values()), f"False conservation breach on flash crowd: {res_flash}")

        # 2. Stealth amplification storm (persistence jumps 5x alone while peers stay calm!)
        amp = {
            "aws:teastore-webui": {"qps": 12.0},
            "aws:teastore-auth": {"qps": 11.0},
            "aws:teastore-image": {"qps": 17.0},
            "aws:teastore-recommender": {"qps": 8.5},
            "azure:teastore-persistence": {"qps": 160.0},  # 6x expected (~26)
            "aws:teastore-registry": {"qps": 5.0},
        }
        res_amp = model.score_cycle(amp)
        self.assertTrue(res_amp["azure:teastore-persistence"]["breached"])
        self.assertEqual(res_amp["azure:teastore-persistence"]["direction"], "AMPLIFICATION")
        # Innocent peers MUST be exonerated by counterfactual single-outlier substitution!
        for peer in ("aws:teastore-webui", "aws:teastore-auth", "aws:teastore-image", "aws:teastore-recommender"):
            self.assertFalse(res_amp[peer]["breached"], f"Innocent peer {peer} falsely blamed during amplification!")

        # 3. Stealth silent blackhole (recommender drops to 0.0 while peers stay active!)
        bh = {
            "aws:teastore-webui": {"qps": 12.0},
            "aws:teastore-auth": {"qps": 11.0},
            "aws:teastore-image": {"qps": 17.0},
            "aws:teastore-recommender": {"qps": 0.0},
            "azure:teastore-persistence": {"qps": 26.0},
            "aws:teastore-registry": {"qps": 5.0},
        }
        res_bh = model.score_cycle(bh)
        self.assertTrue(res_bh["aws:teastore-recommender"]["breached"])
        self.assertEqual(res_bh["aws:teastore-recommender"]["direction"], "BLACKHOLE")
        for peer in ("aws:teastore-webui", "aws:teastore-auth", "aws:teastore-image", "azure:teastore-persistence"):
            self.assertFalse(res_bh[peer]["breached"], f"Innocent peer {peer} falsely blamed during blackhole!")

        # 4. Uncoupled heartbeat node MUST be excluded from ALL peer predictor lists ->
        #    arbitrary registry QPS shifts (5 -> 0.2 or 5 -> 50) change coupled z-scores by 0!
        for svc, sm in model.service_models.items():
            if sm["coupled"]:
                self.assertNotIn("teastore-registry", sm["peers"])
        reg_low = {**flash, "aws:teastore-registry": {"qps": 0.2}}
        res_reg_low = model.score_cycle(reg_low)
        self.assertAlmostEqual(
            res_flash["azure:teastore-persistence"]["signed_z"],
            res_reg_low["azure:teastore-persistence"]["signed_z"],
            places=5,
        )

        # 5. Extreme 100x flash crowd & idle night (0 QPS) -> 0 breaches (exact scale invariance!)
        flash100 = {k: {"qps": (5.0 if "registry" in k else v["qps"] * 20.0)} for k, v in flash.items()}
        self.assertFalse(any(v["breached"] for v in model.score_cycle(flash100).values()))
        idle_night = {k: {"qps": (5.0 if "registry" in k else 0.0)} for k, v in flash.items()}
        self.assertFalse(any(v["breached"] for v in model.score_cycle(idle_night).values()))

        # 6. Simultaneous opposite-sign dual-entity stealth fault (pers amp + rec blackhole)
        dual = {**amp, "aws:teastore-recommender": {"qps": 0.05}}
        res_dual = model.score_cycle(dual)
        self.assertTrue(res_dual["azure:teastore-persistence"]["breached"])
        self.assertEqual(res_dual["azure:teastore-persistence"]["direction"], "AMPLIFICATION")
        self.assertTrue(res_dual["aws:teastore-recommender"]["breached"])
        self.assertEqual(res_dual["aws:teastore-recommender"]["direction"], "BLACKHOLE")
        for peer in ("aws:teastore-webui", "aws:teastore-auth", "aws:teastore-image"):
            self.assertFalse(res_dual[peer]["breached"], f"Innocent peer {peer} blamed during dual fault!")

        # 7. Missing 1 peer (teastore-image pod restarting) MUST NOT blind traffic conservation!
        partial_amp = {k: v for k, v in amp.items() if "image" not in k}
        res_partial = model.score_cycle(partial_amp)
        self.assertTrue(res_partial["azure:teastore-persistence"]["breached"])
        self.assertEqual(res_partial["azure:teastore-persistence"]["direction"], "AMPLIFICATION")


class ProactiveHealthForecasterTests(unittest.TestCase):
    def test_healthy_gc_sawtooth_raises_zero_warnings_while_leak_predicts_early(self):
        pf = ProactiveHealthForecaster()
        # Healthy sawtooth: RAM rises 40->84% and drops back on GC, low GC pause rate
        for step in range(25):
            ram = 40.0 + (step % 6) * 8.8
            res = pf.update("aws:teastore-auth", step * 10.0, {
                "max_pod_ram_pct": ram, "ram_floor_2m_pct": 40.0,
                "gc_pause_rate": 0.002, "server_latency_p95": 0.02, "max_pod_cpu_pct": 15.0,
            })
            self.assertFalse(res["early_warning"], f"False sawtooth warning at step {step}: {res}")

        # Healthy flash-crowd young-gen GC surge (QPS jumps 15 -> 105, RAM 80%, flat floor 58%)
        # must NOT fire false OOM early warnings!
        pf_flash = ProactiveHealthForecaster()
        for step in range(12):
            qps_v = 15.0 if step < 6 else 15.0 + (step - 5) * 16.0
            gc_v = 0.005 if step < 6 else 0.015 + (step - 5) * 0.012
            res = pf_flash.update("aws:teastore-webui", step * 10.0, {
                "qps": qps_v, "max_pod_ram_pct": 79.0 if step >= 6 else 58.0,
                "ram_floor_2m_pct": 58.0, "gc_pause_rate": gc_v, "server_latency_p95": 0.47, "max_pod_cpu_pct": 35.0,
            })
            self.assertFalse(res["early_warning"], f"False flash-crowd OOM EW at step {step}: {res}")

        # Real GC-thrashing memory leak (flat QPS, heap pinned >=76% while GC climbs monotonically)
        caught = False
        for step in range(8):
            res = pf.update("azure:teastore-persistence", step * 10.0, {
                "qps": 28.0,
                "max_pod_ram_pct": 76.0 + step * 1.6,
                "ram_floor_2m_pct": 50.0,  # 2m floor still lagging behind!
                "gc_pause_rate": 0.01 + step * 0.015,
                "server_latency_p95": 0.03,
                "max_pod_cpu_pct": 25.0,
            })
            if res["early_warning"]:
                caught = True
                self.assertEqual(res["warning_type"], "PREDICTED_OOM_MEMORY_LEAK")
                self.assertIsNotNone(res["time_to_breach_seconds"])
                break
        self.assertTrue(caught, "ProactiveHealthForecaster failed to catch GC-pinning memory leak")


class LogIntelligenceTests(unittest.TestCase):
    def test_drain_template_mining_and_anti_poisoning(self):
        parser = StreamingDrainParser()
        p1 = parser.parse("2026-12-05T01:00:01Z ERROR HikariPool-1 connection timeout after 3001ms to 10.42.0.9:3306")
        p2 = parser.parse("2026-12-05T01:00:05Z ERROR HikariPool-2 connection timeout after 3045ms to 10.42.0.14:3306")
        self.assertEqual(p1["cluster_id"], p2["cluster_id"])
        self.assertIn("DB_ERROR_LOCK", p2["semantic_tags"])

        # Anti-self-poisoning test: repeated silent error bursts must NOT be learned into normal baseline!
        analyzer = LogAnomalyAnalyzer()
        normal_msgs = ["INFO Request id=101 ok in 5ms", "INFO Request id=102 ok in 6ms"] * 4
        fault_msgs = [
            "ERROR java.lang.OutOfMemoryError: Java heap space at com.teastore.Cache.put",
            "ERROR java.lang.OutOfMemoryError: Java heap space at com.teastore.Cache.put",
            "ERROR java.lang.OutOfMemoryError: GC overhead limit exceeded",
        ]
        for _ in range(4):
            r_norm = analyzer.observe_window("azure:teastore-persistence", normal_msgs, learn_baseline=True)
            self.assertLess(r_norm["log_anomaly_score"], 1.0)

        r_f1 = analyzer.observe_window("azure:teastore-persistence", fault_msgs, learn_baseline=True)
        r_f2 = analyzer.observe_window("azure:teastore-persistence", fault_msgs, learn_baseline=True)
        self.assertGreaterEqual(r_f1["log_anomaly_score"], 3.0)
        self.assertGreaterEqual(r_f2["log_anomaly_score"], 3.0, "Log baseline was poisoned by first fault cycle!")
        self.assertGreater(len(r_f2["distilled_templates"]), 0)


class CausalRCAAndRemediationTests(unittest.TestCase):
    def test_cascading_failure_pinpoints_downstream_root_cause(self):
        rca = MultimodalCausalRCAEngine()
        ent_res = {
            "aws:teastore-webui": {
                "stgat_score": 5.2, "z_vec": np.array([0.2, 5.8, 5.2, 0.0, 0.2, 0.1, 0.0, 0.0]),
                "raw": {"server_latency_p95": 0.55, "client_latency_p95": 0.50, "max_pod_cpu_pct": 15.0},
                "counterfactual_attr": np.array([0, 0.5, 0.5, 0, 0, 0, 0, 0]),
            },
            "azure:teastore-persistence": {
                "stgat_score": 3.4, "z_vec": np.array([0.2, 4.9, 0.0, 0.0, 0.2, 0.1, 0.0, 0.0]),
                "raw": {"server_latency_p95": 0.42, "client_latency_p95": 0.01, "max_pod_cpu_pct": 20.0},
                "counterfactual_attr": np.array([0, 0.95, 0.05, 0, 0, 0, 0, 0]),
            },
            "aws:teastore-auth": {"stgat_score": 0.1, "z_vec": np.zeros(8), "raw": {}, "counterfactual_attr": np.zeros(8)},
        }
        trace = {
            "self_times": {"aws:teastore-webui": 15.0, "azure:teastore-persistence": 410.0},
            "server_times": {"aws:teastore-webui": 550.0, "azure:teastore-persistence": 420.0},
            "db_time_ms": 380.0, "db_entity": "azure:teastore-persistence",
        }
        res = rca.localize(ent_res, FEATURES, trace_summary=trace)
        self.assertEqual(res["root_cause_entity"], "azure:teastore-persistence")
        self.assertEqual(res["fault_type"], "DATABASE_BOTTLENECK")
        self.assertIn("azure:teastore-persistence [ROOT_CAUSE]", res["causal_chain"])

        # Incident memory retrieval + Runbook RAG + Telegram HTML escaping
        bank = IncidentMemoryBank.build_default_seed()
        matches = bank.retrieve_similar(res["fault_embedding"], top_k=2)
        self.assertGreater(len(matches), 0)
        self.assertEqual(matches[0]["fault_type"], "DATABASE_BOTTLENECK")

        advisor = RunbookRAGAdvisor()
        rem = advisor.advise("DATABASE_BOTTLENECK", "azure:teastore-persistence", res["causes"])
        self.assertIn("runbook-07", rem["runbook_file"])
        self.assertGreater(len(rem["mitigations"]), 0)

        brief = synthesize_incident_brief(res, {"conformal_p_value": 0.0005, "surprise_bits": 11.0}, [], matches, rem, trace)
        tg = format_telegram_alert("azure:teastore-persistence", 99.0, 5.2, "ALERT", res["causes"], trace, incident_brief=brief)
        self.assertIn("DATABASE_BOTTLENECK", tg)
        self.assertIn("runbook-07", tg)

    def test_healthy_registry_sink_cannot_hijack_ppr_root_cause(self):
        """Regression test from live 3-cluster DB lock campaign: healthy high-in-degree
        service discovery (`aws:teastore-registry`) must never steal Rank #1 from
        anomalous `azure:teastore-persistence`."""
        rca = MultimodalCausalRCAEngine()
        ent_res = {
            "azure:teastore-persistence": {
                "stgat_score": 7.65,
                "z_vec": np.array([0.1, 10.0, 0.0, 0.0, 0.2, 0.1, 0.0, 0.0]),
                "raw": {"server_latency_p95": 0.435, "client_latency_p95": 0.024, "max_pod_cpu_pct": 3.8},
                "counterfactual_attr": np.array([0, 0.90, 0.0, 0, 0, 0.10, 0, 0]),
            },
            "aws:teastore-webui": {
                "stgat_score": 7.20,
                "z_vec": np.array([0.0, 8.5, 0.0, 0.0, 0.1, 0.1, 0.0, 0.0]),
                "raw": {"server_latency_p95": 1.65, "client_latency_p95": 0.005, "max_pod_cpu_pct": 5.0},
                "counterfactual_attr": np.array([0, 0.95, 0.0, 0, 0, 0.05, 0, 0]),
            },
            "aws:teastore-registry": {
                "stgat_score": 0.015,
                "z_vec": np.array([-0.3, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
                "raw": {"server_latency_p95": 0.005, "client_latency_p95": 0.005, "max_pod_cpu_pct": 0.5},
                "counterfactual_attr": np.array([1.0, 0, 0, 0, 0, 0, 0, 0]),
            },
        }
        trace = {
            "self_times": {"aws:teastore-webui": 15.0, "azure:teastore-persistence": 355.0, "aws:teastore-registry": 5.0},
            "server_times": {"aws:teastore-webui": 1650.0, "azure:teastore-persistence": 435.0, "aws:teastore-registry": 5.0},
            "db_time_ms": 351.0,
            "db_entity": "azure:teastore-persistence",
            "call_edges": {
                "aws:teastore-webui->azure:teastore-persistence": 5.0,
                "aws:teastore-webui->aws:teastore-registry": 5.0,
                "azure:teastore-persistence->aws:teastore-registry": 5.0,
            },
        }
        res = rca.localize(ent_res, FEATURES, trace_summary=trace)
        self.assertEqual(res["root_cause_entity"], "azure:teastore-persistence")
        self.assertEqual(res["fault_type"], "DATABASE_BOTTLENECK")

    def test_physical_plausibility_guards_and_wan_spanmetrics_fallback(self):
        """Regression tests from live 3-cluster campaign:
        1. MariaDB `[Warning] Aborted connection ... Got timeout` stays WARN, not ERROR.
        2. Pure availability outage (`probe_ok=False, model_alert=False`) classifies as
           SERVICE_AVAILABILITY_OUTAGE on `aws:teastore-webui`, never CPU or OOM.
        3. High `client_latency_p95` with fast `server_latency_p95` infers CROSS_CLOUD_WAN_DELAY
           even when Tempo drops slow cross-cloud spans.
        """
        from models.log_intelligence import classify_severity
        from models.causal_rca import classify_fault_mechanism

        self.assertEqual(
            classify_severity(
                "2026-12-04 18:22:36 42 [Warning] Aborted connection 42 to db: 'teadb' (Got timeout reading communication packets)"
            ),
            "WARN",
        )
        self.assertEqual(
            classify_severity("ERROR HikariPool-1 - Connection is not available, request timed out after 30001ms"),
            "ERROR",
        )

        # Normal RAM (49%) & GC (0.000s/s) must never be misclassified as MEMORY_LEAK_GC_STALL
        cls_healthy_ram = classify_fault_mechanism(
            cf_attr={"ram_floor_2m_pct": 0.75, "max_pod_ram_pct": 0.25},
            raw_metrics={"ram_floor_2m_pct": 49.0, "max_pod_ram_pct": 62.6, "gc_pause_rate": 0.0, "max_pod_cpu_pct": 3.0},
            z_map={"ram_floor_2m_pct": 1.0, "max_pod_ram_pct": 1.1},
        )
        self.assertNotEqual(cls_healthy_ram["fault_type"], "MEMORY_LEAK_GC_STALL")

        # Pure availability outage (probe fail, model healthy)
        rca = MultimodalCausalRCAEngine()
        ent_outage = {
            "aws:teastore-webui": {
                "stgat_score": 1.04, "z_vec": np.zeros(8),
                "raw": {"server_latency_p95": 0.455, "max_pod_cpu_pct": 0.9, "ram_floor_2m_pct": 67.3},
                "counterfactual_attr": np.array([0, 0, 0, 0, 0, 1.0, 0, 0]),
            },
            "aws:teastore-registry": {
                "stgat_score": 0.30, "z_vec": np.zeros(8),
                "raw": {"server_latency_p95": 0.005, "max_pod_cpu_pct": 0.5},
                "counterfactual_attr": np.array([0, 0, 0, 0, 1.0, 0, 0, 0]),
            },
        }
        res_out = rca.localize(ent_outage, FEATURES, trace_summary={}, probe_ok=False, model_alert=False)
        self.assertEqual(res_out["fault_type"], "SERVICE_AVAILABILITY_OUTAGE")
        self.assertEqual(res_out["root_cause_entity"], "aws:teastore-webui")

        # Cross-cloud WAN physics fallback (Tempo wan_links empty, client_latency_p95=242ms vs server=5ms)
        ent_wan = {
            "aws:teastore-webui": {
                "stgat_score": 7.1, "z_vec": np.array([0.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
                "raw": {"server_latency_p95": 4.5, "client_latency_p95": 0.005, "max_pod_cpu_pct": 5.0},
                "counterfactual_attr": np.array([0, 0.92, 0.0, 0, 0, 0.08, 0, 0]),
            },
            "azure:teastore-persistence": {
                "stgat_score": 6.5, "z_vec": np.array([0.0, 0.0, 6.2, 0.0, 0.0, 0.0, 0.0, 0.0]),
                "raw": {"server_latency_p95": 0.005, "client_latency_p95": 0.242, "max_pod_cpu_pct": 5.0, "gc_pause_rate": 0.001},
                "counterfactual_attr": np.array([0, 0.0, 0.90, 0, 0, 0.10, 0, 0]),
            },
        }
        res_wan = rca.localize(ent_wan, FEATURES, trace_summary={"wan_links": {}})
        self.assertEqual(res_wan["root_cause_entity"], "azure:teastore-persistence")
        self.assertEqual(res_wan["fault_type"], "CROSS_CLOUD_WAN_DELAY")
        self.assertTrue(any("CROSS_CLOUD_WAN_DELAY" in c for c in res_wan["causes"]))

        # Regression test: healthy T_WAN=22ms during TRAFFIC_AMPLIFICATION_STORM must NEVER
        # emit a spurious `[CROSS_CLOUD_WAN_DELAY] ... (T_WAN=22ms)` cause!
        tc_amp = {
            "azure:teastore-persistence": {
                "coupled": True, "observed_qps": 165.0, "expected_qps": 30.0,
                "signed_z": 7.4, "abs_z": 7.4, "threshold_z": 4.6,
                "direction": "AMPLIFICATION", "breached": True, "peer_median_qps": 10.0,
            },
            "aws:teastore-recommender": {
                "coupled": True, "observed_qps": 0.1, "expected_qps": 2.5,
                "signed_z": -5.1, "abs_z": 5.1, "threshold_z": 4.6,
                "direction": "BLACKHOLE", "breached": True, "peer_median_qps": 10.0,
            },
        }
        ent_dual = {
            "azure:teastore-persistence": {
                "stgat_score": 0.5, "z_vec": np.array([3.5, 0.0, 5.6, 0.0, 0.2, 0.0, 0.0, 0.0]),
                "raw": {"qps": 165.0, "server_latency_p95": 0.005, "client_latency_p95": 0.220, "max_pod_cpu_pct": 8.0},
                "counterfactual_attr": np.array([0, 0, 0.95, 0, 0.05, 0, 0, 0]),
            },
            "aws:teastore-recommender": {
                "stgat_score": 0.2, "z_vec": np.zeros(8),
                "raw": {"qps": 0.1, "server_latency_p95": 0.005, "client_latency_p95": 0.015, "max_pod_cpu_pct": 1.2},
                "counterfactual_attr": np.zeros(8),
            },
        }
        res_dual_rca = rca.localize(
            ent_dual,
            FEATURES,
            trace_summary={"wan_links": {"aws->azure (azure:teastore-persistence)": 22.0}},
            traffic_conservation_map=tc_amp,
        )
        self.assertFalse(any("CROSS_CLOUD_WAN_DELAY" in c for c in res_dual_rca["causes"]))
        self.assertEqual(res_dual_rca["root_cause_entity"], "azure:teastore-persistence")
        self.assertEqual(res_dual_rca["fault_type"], "TRAFFIC_AMPLIFICATION_STORM")
        self.assertTrue(
            any(co["entity"] == "aws:teastore-recommender" and co["fault_type"] == "SILENT_TRAFFIC_BLACKHOLE"
                for co in res_dual_rca["co_active_entities"]),
            f"Co-active simultaneous blackhole was masked: {res_dual_rca}",
        )


class V4EndToEndSavedModelTests(unittest.TestCase):
    def test_saved_v4_model_loads_scores_and_exports_prometheus_metrics(self):
        cfg_path = os.path.join(REPO_ROOT, "ai-engine", "configs", "model_config_v4.yaml")
        ckpt_path = os.path.join(REPO_ROOT, "ai-engine", "models", "saved_v4", "stgat_predictor.pt")
        if not os.path.isfile(ckpt_path):
            self.skipTest("saved_v4 checkpoint not yet trained")

        engine = MultiCloudAIOpsV4Engine(cfg_path, enable_loki=False)
        entities = ["aws:teastore-webui", "azure:teastore-persistence"]
        bufs = {e: [np.zeros(8, dtype=np.float32) for _ in range(engine.window_size)] for e in entities}
        raw = {e: {f: 0.0 for f in FEATURES} for e in entities}
        out = engine.score_graph_cycle(bufs, raw, {e: True for e in entities}, {e: True for e in entities}, now=1000.0)
        self.assertFalse(out["dw_res"]["is_sustained_anomaly"])

        prom = format_prometheus_metrics({"verdict": "HEALTHY", "loki_ok": True}, out["entity_results"], {}, 50.0, True)
        for metric_name in (
            "ai_conformal_p_value",
            "ai_early_warning_risk_percent",
            "ai_predicted_time_to_breach_seconds",
            "ai_log_anomaly_score",
            "ai_causal_rca_score",
            "ai_drift_detected",
            "ai_loki_query_ok",
            "ai_conformal_martingale_log_wealth",
            "ai_traffic_conservation_z",
        ):
            self.assertIn(metric_name, prom)


if __name__ == "__main__":
    unittest.main()
