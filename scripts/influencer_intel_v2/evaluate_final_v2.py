"""Stage 6: Locked Final Evaluation comparing Usual-Result Baseline, v1, v2, and Gemini LLM Baseline.

SAFETY GATE:
- Refuses to run unless models/influencer_intel_v2/freeze_manifest.json exists with status == FROZEN.
- Does NOT modify any model, dataset, or v1 artifact.
- Uses 1,000-repetition creator-cluster bootstrap (seed=42) for 95% CIs.
"""
from __future__ import annotations

import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_V1 = BASE_DIR / "data" / "processed" / "influencer_intel_training_dataset.csv"
DATA_V2 = BASE_DIR / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"
MODEL_V1_DIR = BASE_DIR / "models" / "influencer_intel"
MODEL_V2_DIR = BASE_DIR / "models" / "influencer_intel_v2"
REP_DIR = BASE_DIR / "reports" / "influencer_intel_v2"
LLM_CSV = REP_DIR / "llm_baseline_predictions.csv"


def creator_bootstrap_ci(
    channel_ids: np.ndarray,
    y_true: np.ndarray,
    preds_model: np.ndarray,
    preds_ref: np.ndarray,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict:
    """Resample creators (channel_id), NOT individual posts."""
    tmp = pd.DataFrame({
        "channel_id": channel_ids,
        "abs_err_ref": np.abs(y_true - preds_ref),
        "abs_err_model": np.abs(y_true - preds_model),
    })
    by_c = tmp.groupby("channel_id").agg(
        n=("abs_err_ref", "size"),
        sum_ref=("abs_err_ref", "sum"),
        sum_mod=("abs_err_model", "sum"),
    )
    cn = by_c["n"].values
    cr = by_c["sum_ref"].values
    cm = by_c["sum_mod"].values
    k = len(cn)
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = rng.integers(0, k, size=k)
        tot = cn[idx].sum()
        diffs[b] = (cr[idx].sum() - cm[idx].sum()) / tot
    mae_ref = float(cr.sum() / cn.sum())
    mae_mod = float(cm.sum() / cn.sum())
    imp = mae_ref - mae_mod
    pct = (imp / mae_ref * 100.0) if mae_ref > 0 else 0.0
    ci_lo, ci_hi = float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))
    return {
        "n_posts": int(cn.sum()),
        "n_creators": int(k),
        "ref_mae": round(mae_ref, 5),
        "model_mae": round(mae_mod, 5),
        "mae_improvement": round(imp, 5),
        "pct_improvement": round(pct, 3),
        "ci_95_low": round(ci_lo, 5),
        "ci_95_high": round(ci_hi, 5),
        "ci_strictly_above_zero": bool(ci_lo > 0.0),
    }


def make_h3_frame(df: pd.DataFrame, feat_cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for c in feat_cols:
        h3c = f"h3_{c}"
        if h3c in out.columns:
            out[c] = out[h3c]
    return out


def compute_v2_intervals(df: pd.DataFrame, preds: np.ndarray, cfg_v2: dict) -> tuple[np.ndarray, np.ndarray]:
    pi = cfg_v2["pi_calibration"]
    a, b = pi["blend_a"], pi["blend_b"]
    q10, q90 = pi["q10_scaled"], pi["q90_scaled"]
    s = np.clip(a + b * df["hist_log_std_views"].fillna(0.7).values, 0.25, 3.0)
    return preds + q10 * s, preds + q90 * s


def main():
    manifest_path = MODEL_V2_DIR / "freeze_manifest.json"
    if not manifest_path.exists():
        raise RuntimeError("REFUSED: v2 is not frozen yet! Run freeze_v2.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "FROZEN":
        raise RuntimeError("REFUSED: freeze_manifest.json status != FROZEN.")

    pipe_v1 = joblib.load(MODEL_V1_DIR / "influencer_intel_model.joblib")
    cfg_v1 = json.loads((MODEL_V1_DIR / "model_config.json").read_text(encoding="utf-8"))
    feats_v1 = cfg_v1["numeric_features"] + cfg_v1["categorical_features"]
    v1_q10_r = cfg_v1["tuning_calibrated_interval_offsets"]["q10_residual"]
    v1_q90_r = cfg_v1["tuning_calibrated_interval_offsets"]["q90_residual"]
    base_q10 = cfg_v1["baseline_training_interval"]["q10"]
    base_q90 = cfg_v1["baseline_training_interval"]["q90"]

    pipe_v2 = joblib.load(MODEL_V2_DIR / "influencer_intel_v2_model.joblib")
    cfg_v2 = json.loads((MODEL_V2_DIR / "model_config_v2.json").read_text(encoding="utf-8"))
    feats_v2 = cfg_v2["numeric_features"] + cfg_v2["categorical_features"]

    df_v1 = pd.read_csv(DATA_V1)
    df_v2 = pd.read_csv(DATA_V2)

    # Align strictly by video_id for identical slices
    ft_v1 = df_v1[df_v1["date_split"] == "final_test"].set_index("video_id")
    ft_v2 = df_v2[df_v2["date_split"] == "final_test"].set_index("video_id")
    common_ids = sorted(set(ft_v1.index) & set(ft_v2.index))
    ft_v1 = ft_v1.loc[common_ids].reset_index()
    ft_v2 = ft_v2.loc[common_ids].reset_index()
    assert np.allclose(ft_v1["target"].values, ft_v2["target"].values, atol=1e-7), "Target mismatch between v1 and v2!"

    slices = [
        ("final_test_training_creators", ft_v2["creator_split"] == "training_creator", False),
        ("final_test_unseen_all_history", ft_v2["creator_split"] == "unseen_creator", False),
        ("final_test_unseen_latest_3", ft_v2["creator_split"] == "unseen_creator", True),
        ("final_test_combined", np.ones(len(ft_v2), dtype=bool), False),
    ]

    all_rows = []
    json_out = {"freeze_manifest_sha256_model": manifest["hashes_sha256"]["frozen_model_joblib"], "slices": {}}

    for sname, mask, use_h3 in slices:
        s1 = ft_v1[mask].copy().reset_index(drop=True)
        s2 = ft_v2[mask].copy().reset_index(drop=True)
        y = s2["target"].values
        cids = s2["channel_id"].values

        p_base = np.zeros_like(y)
        base_lo = np.full_like(y, base_q10)
        base_hi = np.full_like(y, base_q90)

        if use_h3:
            X1 = make_h3_frame(s1, feats_v1)[feats_v1]
            s2_h3 = make_h3_frame(s2, feats_v2)
            X2 = s2_h3[feats_v2]
            p_v1 = pipe_v1.predict(X1)
            p_v2 = pipe_v2.predict(X2)
            v2_lo, v2_hi = compute_v2_intervals(s2_h3, p_v2, cfg_v2)
        else:
            p_v1 = pipe_v1.predict(s1[feats_v1])
            p_v2 = pipe_v2.predict(s2[feats_v2])
            v2_lo, v2_hi = compute_v2_intervals(s2, p_v2, cfg_v2)

        v1_lo, v1_hi = p_v1 + v1_q10_r, p_v1 + v1_q90_r

        slice_res = {}
        for label, preds, lo, hi in [
            ("UsualResultBaseline", p_base, base_lo, base_hi),
            ("InfluencerIntel_v1", p_v1, v1_lo, v1_hi),
            ("InfluencerIntel_v2", p_v2, v2_lo, v2_hi),
        ]:
            b_vs_base = creator_bootstrap_ci(cids, y, preds, p_base, n_boot=1000, seed=42)
            cov = float(np.mean((y >= lo) & (y <= hi)) * 100.0)
            wid = float(np.mean(hi - lo))
            row = {
                "slice": sname,
                "model": label,
                "n_posts": len(y),
                "n_creators": int(s2["channel_id"].nunique()),
                "mae": b_vs_base["model_mae"],
                "baseline_mae": b_vs_base["ref_mae"],
                "mae_imp_vs_base": b_vs_base["mae_improvement"],
                "pct_imp_vs_base": b_vs_base["pct_improvement"],
                "ci_95_low_vs_base": b_vs_base["ci_95_low"],
                "ci_95_high_vs_base": b_vs_base["ci_95_high"],
                "ci_gt_0_vs_base": b_vs_base["ci_strictly_above_zero"],
                "cov_80_pct": round(cov, 2),
                "mean_width_80": round(wid, 4),
            }
            all_rows.append(row)
            slice_res[label] = row

        # Direct bootstrap v2 vs v1
        b_v2_vs_v1 = creator_bootstrap_ci(cids, y, p_v2, p_v1, n_boot=1000, seed=42)
        slice_res["v2_vs_v1_bootstrap"] = b_v2_vs_v1
        json_out["slices"][sname] = slice_res

    # Evaluate on matched 200-post LLM baseline subset
    if LLM_CSV.exists():
        llm_df = pd.read_csv(LLM_CSV)
        llm_ok = llm_df[llm_df["status"] == "OK"].copy()
        llm_ok_ids = llm_ok["video_id"].tolist()
        m1 = ft_v1.set_index("video_id").loc[llm_ok_ids].reset_index()
        m2 = ft_v2.set_index("video_id").loc[llm_ok_ids].reset_index()
        y_m = llm_ok["actual_target"].values
        c_m = m2["channel_id"].values
        p_llm = llm_ok["predicted_target"].values
        l_lo, l_hi = llm_ok["low_80"].values, llm_ok["high_80"].values
        p_b = np.zeros_like(y_m)
        p_1 = pipe_v1.predict(m1[feats_v1])
        p_2 = pipe_v2.predict(m2[feats_v2])
        v2_lo, v2_hi = compute_v2_intervals(m2, p_2, cfg_v2)

        json_out["llm_200_matched"] = {}
        for sub_name, sub_mask in [
            ("llm_200_all", np.ones(len(y_m), dtype=bool)),
            ("llm_100_training_creators", llm_ok["creator_split"].values == "training_creator"),
            ("llm_100_unseen_creators", llm_ok["creator_split"].values == "unseen_creator"),
        ]:
            sub_res = {}
            for lbl, pr, lo, hi in [
                ("UsualResultBaseline", p_b[sub_mask], np.full(sub_mask.sum(), base_q10), np.full(sub_mask.sum(), base_q90)),
                ("Gemini_LLM_Baseline", p_llm[sub_mask], l_lo[sub_mask], l_hi[sub_mask]),
                ("InfluencerIntel_v1", p_1[sub_mask], p_1[sub_mask] + v1_q10_r, p_1[sub_mask] + v1_q90_r),
                ("InfluencerIntel_v2", p_2[sub_mask], v2_lo[sub_mask], v2_hi[sub_mask]),
            ]:
                bs = creator_bootstrap_ci(c_m[sub_mask], y_m[sub_mask], pr, p_b[sub_mask], n_boot=1000, seed=42)
                cov = float(np.mean((y_m[sub_mask] >= lo) & (y_m[sub_mask] <= hi)) * 100.0)
                wid = float(np.mean(hi - lo))
                row = {
                    "slice": sub_name,
                    "model": lbl,
                    "n_posts": int(sub_mask.sum()),
                    "n_creators": int(pd.Series(c_m[sub_mask]).nunique()),
                    "mae": bs["model_mae"],
                    "baseline_mae": bs["ref_mae"],
                    "mae_imp_vs_base": bs["mae_improvement"],
                    "pct_imp_vs_base": bs["pct_improvement"],
                    "ci_95_low_vs_base": bs["ci_95_low"],
                    "ci_95_high_vs_base": bs["ci_95_high"],
                    "ci_gt_0_vs_base": bs["ci_strictly_above_zero"],
                    "cov_80_pct": round(cov, 2),
                    "mean_width_80": round(wid, 4),
                }
                all_rows.append(row)
                sub_res[lbl] = row
            sub_res["v2_vs_llm_bootstrap"] = creator_bootstrap_ci(c_m[sub_mask], y_m[sub_mask], p_2[sub_mask], p_llm[sub_mask], n_boot=1000, seed=42)
            json_out["llm_200_matched"][sub_name] = sub_res

    out_csv = REP_DIR / "final_evaluation_metrics.csv"
    out_json = REP_DIR / "final_evaluation_metrics.json"
    pd.DataFrame(all_rows).to_csv(out_csv, index=False)
    out_json.write_text(json.dumps(json_out, indent=2), encoding="utf-8")
    print(f"Saved {out_csv} and {out_json}")
    print(pd.DataFrame(all_rows).to_string(index=False))


if __name__ == "__main__":
    main()
