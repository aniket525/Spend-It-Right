"""Tiered read-only inference router combining:
  - k = 0     : baseline_zero_history
  - k = 1..5  : F3_compact_ridge_EB_PI
  - k = 6..9  : F2_v2_shrunk_0p5_EB_PI
  - k >= 10   : frozen_v2_full_history

Does NOT modify v1 or frozen v2 model files.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
V2_DIR = BASE_DIR / "models" / "influencer_intel_v2"
CS_DIR = BASE_DIR / "models" / "influencer_intel_cold_start"

sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_v2"))
from test_v2_safety import assert_no_forbidden_features


class InfluencerIntelRouter:
    def __init__(self, v2_dir: Path = V2_DIR, cs_dir: Path = CS_DIR):
        self.pipe_v2 = joblib.load(v2_dir / "influencer_intel_v2_model.joblib")
        self.cfg_v2 = json.loads((v2_dir / "model_config_v2.json").read_text(encoding="utf-8"))
        self.feats_v2 = self.cfg_v2["numeric_features"] + self.cfg_v2["categorical_features"]
        self.pi_v2 = self.cfg_v2["pi_calibration"]
        assert_no_forbidden_features(self.feats_v2)

        self.cs_bundle = joblib.load(cs_dir / "cold_start_fallback_bundle.joblib")
        self.cs_cfg = json.loads((cs_dir / "cold_start_config.json").read_text(encoding="utf-8"))
        self.f3_pipe = self.cs_bundle["F3_compact_ridge_EB_PI"]["pipe"]
        self.f3_cols = self.cs_bundle["F3_compact_ridge_EB_PI"]["num_cols"] + ["domain"]
        self.f3_q = self.cs_bundle["F3_compact_ridge_EB_PI"]["q_eb"]
        assert_no_forbidden_features(self.f3_cols)

    def _eb_scale(self, domain: str, k_hist: int, std_ddof1: float | None) -> float:
        gvar = float(self.cs_bundle["global_var_prior"])
        dpriors = self.cs_bundle["domain_var_priors"]
        prior = float(dpriors.get(domain, gvar))
        if k_hist < 2 or std_ddof1 is None or not np.isfinite(std_ddof1):
            return float(np.sqrt(prior))
        nu0 = float(self.cs_bundle["nu0"])
        dof = float(k_hist - 1)
        post_var = (dof * (float(std_ddof1) ** 2) + nu0 * prior) / (dof + nu0)
        return float(np.sqrt(max(post_var, 0.25 ** 2)))

    @staticmethod
    def select_route(n_eligible_earlier: int) -> tuple[str, str, str]:
        if isinstance(n_eligible_earlier, bool) or not isinstance(n_eligible_earlier, (int, np.integer)):
            raise ValueError(f"n_eligible_earlier must be an integer, got {n_eligible_earlier!r}")
        k = int(n_eligible_earlier)
        if k < 0:
            raise ValueError("n_eligible_earlier must be >= 0")
        if k == 0:
            return (
                "baseline_zero_history",
                "no_history_baseline",
                "0 eligible earlier posts (>=7 days prior); returning conservative zero-history baseline.",
            )
        if 1 <= k <= 5:
            return (
                "F3_compact_ridge_EB_PI",
                "high_uncertainty_cold_start",
                f"Only {k} eligible earlier post(s) (>=7 days prior); using compact tail-free cold-start fallback (F3) with conservative Empirical-Bayes uncertainty interval.",
            )
        if 6 <= k <= 9:
            return (
                "F2_v2_shrunk_0p5_EB_PI",
                "moderate_cold_start",
                f"{k} eligible earlier posts (>=7 days prior, below the 10-post threshold); using shrunk v2 fallback (F2) with conservative Empirical-Bayes uncertainty interval.",
            )
        return (
            "frozen_v2_full_history",
            "full_history",
            f"{k} eligible earlier posts (>=7 days prior); using frozen Influencer Intel v2 full-history model.",
        )

    def predict_one(self, features: dict, n_eligible_earlier: int) -> dict:
        route, tier, disclosure = self.select_route(n_eligible_earlier)
        k = int(n_eligible_earlier)
        domain = str(features.get("domain", ""))

        if route == "baseline_zero_history":
            s = self._eb_scale(domain, 0, None)
            q10, q90 = float(self.cs_bundle["base_q10"]), float(self.cs_bundle["base_q90"])
            pred, lo, hi = 0.0, q10, q90
        elif route == "F3_compact_ridge_EB_PI":
            row_df = pd.DataFrame([features])
            pred = float(self.f3_pipe.predict(row_df[self.f3_cols])[0])
            s = self._eb_scale(domain, k, features.get("hist_log_std_ddof1"))
            lo = pred + float(self.f3_q[0]) * s
            hi = pred + float(self.f3_q[1]) * s
        elif route == "F2_v2_shrunk_0p5_EB_PI":
            row_df = pd.DataFrame([features])
            v2_pred = float(self.pipe_v2.predict(row_df[self.feats_v2])[0])
            pred = 0.5 * v2_pred
            s = self._eb_scale(domain, k, features.get("hist_log_std_ddof1"))
            q10, q90 = self.cs_bundle["q_eb_base"]
            lo = pred + float(q10) * s
            hi = pred + float(q90) * s
        else:
            row_df = pd.DataFrame([features])
            pred = float(self.pipe_v2.predict(row_df[self.feats_v2])[0])
            std_val = features.get("hist_log_std_views", 0.7)
            std_val = 0.7 if (std_val is None or not np.isfinite(float(std_val))) else float(std_val)
            s = float(np.clip(self.pi_v2["blend_a"] + self.pi_v2["blend_b"] * std_val, 0.25, 3.0))
            lo = pred + float(self.pi_v2["q10_scaled"]) * s
            hi = pred + float(self.pi_v2["q90_scaled"]) * s

        if not (np.isfinite(pred) and np.isfinite(lo) and np.isfinite(hi)) or not (lo <= pred <= hi):
            raise RuntimeError(f"Invalid prediction interval from {route}: [{lo}, {pred}, {hi}]")

        return {
            "route": route,
            "model_used": route,
            "eligible_previous_post_count": k,
            "reliability_tier": tier,
            "history_disclosure": disclosure,
            "predicted_target": pred,
            "predicted_result": pred,
            "low_80": lo,
            "high_80": hi,
            "scale": s,
        }
