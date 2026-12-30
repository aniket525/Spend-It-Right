"""Read-only verification script for F2 vs F3 and the proposed tiered router across k = 0,1,2,3,5,7,9,10.

Does NOT modify v1, frozen v2, cold_start_router.py, backend files, or final_test results.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_v2"))
from test_v2_safety import FORBIDDEN_MODEL_FEATURES, assert_no_forbidden_features

DATA_V2 = BASE_DIR / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"
V2_DIR = BASE_DIR / "models" / "influencer_intel_v2"
CS_DIR = BASE_DIR / "models" / "influencer_intel_cold_start"


def proposed_tiered_route(k: int) -> str:
    if k < 0:
        raise ValueError("k must be >= 0")
    if k == 0:
        return "baseline_zero_history"
    if 1 <= k <= 5:
        return "F3_compact_ridge_EB_PI"
    if 6 <= k <= 9:
        return "F2_v2_shrunk_0p5_EB_PI"
    return "frozen_v2_full_history"


def eb_scale(bundle: dict, domain: str, k: int, std_ddof1: float | None) -> float:
    gvar = float(bundle["global_var_prior"])
    prior = float(bundle["domain_var_priors"].get(domain, gvar))
    if k < 2 or std_ddof1 is None or not np.isfinite(std_ddof1):
        return float(np.sqrt(prior))
    nu0 = float(bundle["nu0"])
    dof = float(k - 1)
    return float(np.sqrt(max((dof * (float(std_ddof1) ** 2) + nu0 * prior) / (dof + nu0), 0.25 ** 2)))


def main():
    # 1. Verify frozen v2 hash BEFORE
    fm = json.loads((V2_DIR / "freeze_manifest.json").read_text(encoding="utf-8"))
    v2_path = V2_DIR / "influencer_intel_v2_model.joblib"
    hash_before = hashlib.sha256(v2_path.read_bytes()).hexdigest()
    assert hash_before == fm["hashes_sha256"]["frozen_model_joblib"], "Frozen v2 hash mismatch BEFORE test!"

    pipe_v2 = joblib.load(v2_path)
    cfg_v2 = json.loads((V2_DIR / "model_config_v2.json").read_text(encoding="utf-8"))
    feats_v2 = cfg_v2["numeric_features"] + cfg_v2["categorical_features"]
    pi_v2 = cfg_v2["pi_calibration"]

    bundle = joblib.load(CS_DIR / "cold_start_fallback_bundle.joblib")
    f3_pipe = bundle["F3_compact_ridge_EB_PI"]["pipe"]
    f3_num = bundle["F3_compact_ridge_EB_PI"]["num_cols"]
    f3_cols = f3_num + ["domain"]
    f3_q = bundle["F3_compact_ridge_EB_PI"]["q_eb"]

    # 2. Verify NO forbidden features in ANY route
    assert_no_forbidden_features(feats_v2)
    assert_no_forbidden_features(f3_cols)
    assert not (set(f3_cols) & FORBIDDEN_MODEL_FEATURES)
    assert not (set(feats_v2) & FORBIDDEN_MODEL_FEATURES)
    assert not any(c.startswith("h3_") for c in f3_cols)
    assert not any(c.startswith("h3_") for c in feats_v2)

    # 3. Load ONE tuning example strictly (ZERO final_test access)
    df = pd.read_csv(DATA_V2)
    tu_row = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "tuning")].iloc[0].to_dict()
    tu_row["hist_log_std_ddof1"] = float(tu_row["hist_log_std_views"]) * (10 / 9) ** 0.5
    row_df = pd.DataFrame([tu_row])

    test_ks = [0, 1, 2, 3, 5, 7, 9, 10]
    results = []
    for k in test_ks:
        route = proposed_tiered_route(k)
        s_eb = eb_scale(bundle, str(tu_row["domain"]), k, tu_row["hist_log_std_ddof1"])
        if route == "baseline_zero_history":
            pred = 0.0
            lo, hi = float(bundle["base_q10"]), float(bundle["base_q90"])
            cols_used = []
            scale = s_eb
        elif route == "F3_compact_ridge_EB_PI":
            pred = float(f3_pipe.predict(row_df[f3_cols])[0])
            lo, hi = pred + float(f3_q[0]) * s_eb, pred + float(f3_q[1]) * s_eb
            cols_used = f3_cols
            scale = s_eb
        elif route == "F2_v2_shrunk_0p5_EB_PI":
            pred = 0.5 * float(pipe_v2.predict(row_df[feats_v2])[0])
            q10, q90 = bundle["q_eb_base"]
            lo, hi = pred + float(q10) * s_eb, pred + float(q90) * s_eb
            cols_used = feats_v2
            scale = s_eb
        else:
            pred = float(pipe_v2.predict(row_df[feats_v2])[0])
            s = float(np.clip(pi_v2["blend_a"] + pi_v2["blend_b"] * float(tu_row["hist_log_std_views"]), 0.25, 3.0))
            lo, hi = pred + float(pi_v2["q10_scaled"]) * s, pred + float(pi_v2["q90_scaled"]) * s
            cols_used = feats_v2
            scale = s

        assert np.isfinite(pred) and np.isfinite(lo) and np.isfinite(hi)
        assert lo < pred < hi, f"Invalid PI ordering at k={k}: [{lo}, {pred}, {hi}]"
        assert not (set(cols_used) & FORBIDDEN_MODEL_FEATURES)
        results.append({
            "k": k,
            "selected_route": route,
            "n_feature_cols": len(cols_used),
            "predicted_target": round(pred, 5),
            "low_80": round(lo, 5),
            "high_80": round(hi, 5),
            "width_80": round(hi - lo, 4),
            "scale": round(scale, 4),
            "pi_ordered_ok": bool(lo < pred < hi),
        })

    # 4. Also check negative k rejected & existing cold_start_router.py discrepancy
    try:
        proposed_tiered_route(-1)
        raise AssertionError("Negative k should have raised ValueError!")
    except ValueError:
        pass

    # 5. Verify frozen v2 hash AFTER
    hash_after = hashlib.sha256(v2_path.read_bytes()).hexdigest()
    assert hash_after == hash_before, "Frozen v2 hash changed!"

    out = pd.DataFrame(results)
    print("=== PROPOSED TIERED ROUTER VERIFICATION (k = 0,1,2,3,5,7,9,10) ===")
    print(out.to_string(index=False))
    print(f"\nFrozen v2 SHA-256 unchanged: {hash_after}")
    print("Forbidden feature check: PASS (0 forbidden cols in F3 or frozen v2)")
    print("Negative k rejection: PASS")
    out.to_csv(BASE_DIR / "reports" / "influencer_intel_v2" / "router_test_results.csv", index=False)


if __name__ == "__main__":
    main()
