"""Read-only IITG EnCode 2027 compliance audit script (Stages 1-3).
Does NOT modify any dataset, split, frozen model, or existing report.
"""
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PROC_DIR = DATA_DIR / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "influencer_intel"


def creator_bootstrap_ci(sub_df: pd.DataFrame, preds: np.ndarray, baseline_preds: np.ndarray, n_boot: int = 1000, seed: int = 42) -> dict:
    """Resample creators (channel_id), NOT individual posts, for 1,000 repetitions."""
    tmp = pd.DataFrame({
        "channel_id": sub_df["channel_id"].values,
        "abs_err_base": np.abs(sub_df["target"].values - baseline_preds),
        "abs_err_model": np.abs(sub_df["target"].values - preds),
    })
    by_c = tmp.groupby("channel_id").agg(
        n=("abs_err_base", "size"),
        sum_base=("abs_err_base", "sum"),
        sum_model=("abs_err_model", "sum"),
    )
    c_n = by_c["n"].values
    c_base = by_c["sum_base"].values
    c_mod = by_c["sum_model"].values
    k = len(c_n)

    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = rng.integers(0, k, size=k)
        tot_n = c_n[idx].sum()
        mae_b = c_base[idx].sum() / tot_n
        mae_m = c_mod[idx].sum() / tot_n
        diffs[b] = mae_b - mae_m  # positive = model better than baseline

    point_base = float(c_base.sum() / c_n.sum())
    point_mod = float(c_mod.sum() / c_n.sum())
    point_diff = point_base - point_mod
    pct_imp = (point_diff / point_base * 100.0) if point_base > 0 else 0.0
    ci_lo, ci_hi = float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))
    return {
        "n_posts": int(c_n.sum()),
        "n_creators": int(k),
        "baseline_mae": round(point_base, 5),
        "model_mae": round(point_mod, 5),
        "mae_improvement": round(point_diff, 5),
        "pct_improvement": round(pct_imp, 3),
        "bootstrap_reps": n_boot,
        "ci_95_low": round(ci_lo, 5),
        "ci_95_high": round(ci_hi, 5),
        "ci_strictly_above_zero": bool(ci_lo > 0.0),
    }


def main():
    with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
        repro_cfg = json.load(f)
    with open(MODEL_DIR / "model_config.json", "r", encoding="utf-8") as f:
        model_cfg = json.load(f)

    master_c = pd.read_csv(DATA_DIR / "master_creators.csv")
    proc_c = pd.read_csv(PROC_DIR / "processed_creators.csv")
    proc_v = pd.read_csv(PROC_DIR / "processed_videos.csv")
    unseen_df = pd.read_csv(COMP_DIR / "unseen_creators.csv")
    train_ds = pd.read_csv(PROC_DIR / "influencer_intel_training_dataset.csv")
    llm_sample = pd.read_csv(PROC_DIR / "influencer_intel_llm_baseline_sample.csv")
    pipe = joblib.load(MODEL_DIR / "influencer_intel_model.joblib")

    # ---- STAGE 1: SPLIT AUDIT ----
    master_ids = master_c["channel_id"].astype(str).str.strip()
    unseen_ids = unseen_df["channel_id"].astype(str).str.strip()
    unseen_set = set(unseen_ids)
    master_set = set(master_ids)

    train_ds["pred_dt"] = pd.to_datetime(train_ds["prediction_date"], utc=True)

    ds_train = train_ds[(train_ds["creator_split"] == "training_creator") & (train_ds["date_split"] == "training")]
    ds_tune = train_ds[(train_ds["creator_split"] == "training_creator") & (train_ds["date_split"] == "tuning")]
    ds_ft_tr = train_ds[(train_ds["creator_split"] == "training_creator") & (train_ds["date_split"] == "final_test")]
    ds_ft_un = train_ds[(train_ds["creator_split"] == "unseen_creator") & (train_ds["date_split"] == "final_test")]

    tr_cids = set(ds_train["channel_id"].astype(str).str.strip())
    tu_cids = set(ds_tune["channel_id"].astype(str).str.strip())
    ft_tr_cids = set(ds_ft_tr["channel_id"].astype(str).str.strip())
    ft_un_cids = set(ds_ft_un["channel_id"].astype(str).str.strip())

    # Check if master_creators reproduces unseen_creators with seed=42
    stage1 = {
        "master_creators_rows": len(master_c),
        "master_unique_channel_ids": int(master_ids.nunique()),
        "master_duplicate_channel_ids": int(master_ids.duplicated().sum()),
        "master_missing_channel_ids": int(master_c["channel_id"].isna().sum()),
        "proc_creators_rows": len(proc_c),
        "proc_videos_rows": len(proc_v),
        "proc_videos_unique_cids": int(proc_v["channel_id"].astype(str).str.strip().nunique()),
        "proc_videos_duplicate_video_ids": int(proc_v["video_id"].duplicated().sum()),
        "required_unseen_10pct": int(round(0.10 * master_ids.nunique())),
        "actual_unseen_rows": len(unseen_df),
        "actual_unseen_unique_ids": int(unseen_ids.nunique()),
        "unseen_duplicate_ids": int(unseen_ids.duplicated().sum()),
        "unseen_missing_ids": int(unseen_df["channel_id"].isna().sum()),
        "unseen_not_in_master": len(unseen_set - master_set),
        "actual_unseen_pct": round((unseen_ids.nunique() / master_ids.nunique()) * 100.0, 2),
        "training_eligible_creators_total": int(master_ids.nunique() - unseen_ids.nunique()),
        "actual_creators_with_rows": {
            "training_split": len(tr_cids),
            "tuning_split": len(tu_cids),
            "final_test_training_creators": len(ft_tr_cids),
            "final_test_unseen_creators": len(ft_un_cids),
        },
        "overlap_train_and_unseen": len(tr_cids & unseen_set),
        "overlap_tune_and_unseen": len(tu_cids & unseen_set),
        "overlap_ft_train_and_unseen": len(ft_tr_cids & unseen_set),
        "unseen_creators_missing_from_final_test": len(unseen_set - ft_un_cids),
        "random_seed": repro_cfg["random_seed"],
    }

    # ---- STAGE 2: LEAKAGE AUDIT ----
    tuning_start = pd.Timestamp(repro_cfg["date_splits_utc"]["tuning_start_inclusive"])
    ft_start = pd.Timestamp(repro_cfg["date_splits_utc"]["final_test_start_inclusive"])
    ft_end = pd.Timestamp(repro_cfg["date_splits_utc"]["final_test_end_exclusive"])

    proc_v["published_dt"] = pd.to_datetime(proc_v["published_at"], utc=True)
    proc_v["views_num"] = pd.to_numeric(proc_v["views"], errors="coerce")
    collected_dates = sorted(proc_v["collected_at"].astype(str).str[:10].unique().tolist())

    # Check target & 7-day lag across ALL rows in train_ds
    check_sample = train_ds
    target_mismatches = 0
    lag_violations = 0
    v_by_c = {cid: g.sort_values("published_dt") for cid, g in proc_v.groupby("channel_id")}
    for _, row in check_sample.iterrows():
        g = v_by_c[row["channel_id"]]
        pred_dt = row["pred_dt"]
        cutoff = pred_dt - pd.Timedelta(days=7)
        elig = g[g["published_dt"] <= cutoff]
        if len(elig) < 10:
            lag_violations += 1
            continue
        last10 = elig.iloc[-10:]
        if (last10["published_dt"] > cutoff).any():
            lag_violations += 1
        exp_usual = float(np.median(last10["views_num"].values))
        exp_target = float(np.log((float(row["actual_views"]) + 1.0) / (exp_usual + 1.0)))
        if abs(exp_target - float(row["target"])) > 1e-6:
            target_mismatches += 1

    # Inspect unseen creators with 0 rows in final_test
    missing_unseen = sorted(unseen_set - ft_un_cids)
    missing_unseen_details = []
    for cid in missing_unseen:
        gv = v_by_c.get(cid)
        n_total = len(gv) if gv is not None else 0
        n_ft = int(((gv["published_dt"] >= ft_start) & (gv["published_dt"] < ft_end)).sum()) if gv is not None else 0
        n_elig_ft_max = int((gv["published_dt"] <= ft_end - pd.Timedelta(days=7)).sum()) if gv is not None else 0
        missing_unseen_details.append({"channel_id": cid, "total_videos": n_total, "videos_in_final_test": n_ft, "max_videos_before_ft_end_minus_7d": n_elig_ft_max})
    stage1["missing_unseen_count"] = len(missing_unseen)
    stage1["missing_unseen_summary"] = {
        "zero_videos_in_final_test": sum(1 for d in missing_unseen_details if d["videos_in_final_test"] == 0),
        "had_videos_in_ft_but_fewer_than_10_elig": sum(1 for d in missing_unseen_details if d["videos_in_final_test"] > 0),
    }

    # Duplicate video_ids across date_splits
    vid_splits = train_ds.groupby("video_id")["date_split"].nunique()
    cross_split_dup_vids = int((vid_splits > 1).sum())

    features = model_cfg["numeric_features"] + model_cfg["categorical_features"]
    forbidden = {"subscribers", "subscriber_count", "actual_views", "views", "likes", "comments", "target", "usual_views"}
    forbidden_in_features = sorted(set(features) & forbidden)

    stage2 = {
        "training_max_date": str(train_ds.loc[train_ds["date_split"] == "training", "pred_dt"].max()),
        "tuning_min_date": str(train_ds.loc[train_ds["date_split"] == "tuning", "pred_dt"].min()),
        "tuning_max_date": str(train_ds.loc[train_ds["date_split"] == "tuning", "pred_dt"].max()),
        "final_test_min_date": str(train_ds.loc[train_ds["date_split"] == "final_test", "pred_dt"].min()),
        "final_test_max_date": str(train_ds.loc[train_ds["date_split"] == "final_test", "pred_dt"].max()),
        "date_boundary_violations": int(
            (train_ds.loc[train_ds["date_split"] == "training", "pred_dt"] >= tuning_start).sum()
            + ((train_ds.loc[train_ds["date_split"] == "tuning", "pred_dt"] < tuning_start) | (train_ds.loc[train_ds["date_split"] == "tuning", "pred_dt"] >= ft_start)).sum()
            + ((train_ds.loc[train_ds["date_split"] == "final_test", "pred_dt"] < ft_start) | (train_ds.loc[train_ds["date_split"] == "final_test", "pred_dt"] >= ft_end)).sum()
        ),
        "cross_split_duplicate_video_ids": cross_split_dup_vids,
        "forbidden_features_present": forbidden_in_features,
        "target_verification_sample": len(check_sample),
        "target_mismatches": target_mismatches,
        "lag_7d_violations": lag_violations,
        "collection_date_span": [collected_dates[0], collected_dates[-1]] if collected_dates else [],
        "unique_collection_dates_count": len(collected_dates),
        "preprocessor_inside_pipeline": hasattr(pipe, "named_steps") and "preprocessor" in pipe.named_steps,
    }

    # ---- STAGE 3: BASELINE, PI & 1,000x CREATOR BOOTSTRAP ----
    q10_res = model_cfg["tuning_calibrated_interval_offsets"]["q10_residual"]
    q90_res = model_cfg["tuning_calibrated_interval_offsets"]["q90_residual"]
    base_q10 = model_cfg["baseline_training_interval"]["q10"]
    base_q90 = model_cfg["baseline_training_interval"]["q90"]

    def make_h3_X(sdf: pd.DataFrame) -> pd.DataFrame:
        X = sdf.copy()
        for col in [
            "hist_log_median_views", "hist_log_mean_views", "hist_log_std_views",
            "hist_trend_3_vs_10", "hist_median_like_rate", "hist_median_engagement_rate",
            "hist_days_since_prev_post", "hist_upload_freq_per_week",
        ]:
            X[col] = X[f"h3_{col}"]
        return X[features]

    boot_results = {}
    slice_specs = [
        ("tuning_training_creators", ds_tune, False),
        ("final_test_training_creators", ds_ft_tr, False),
        ("final_test_unseen_all_history", ds_ft_un, False),
        ("final_test_unseen_latest_3", ds_ft_un, True),
        ("final_test_combined", pd.concat([ds_ft_tr, ds_ft_un], ignore_index=True), False),
    ]
    for sname, sdf, use_h3 in slice_specs:
        X = make_h3_X(sdf) if use_h3 else sdf[features]
        preds = pipe.predict(X)
        res = creator_bootstrap_ci(sdf, preds, np.zeros_like(preds), n_boot=1000, seed=42)
        y = sdf["target"].values
        cov_m = float(np.mean((y >= preds + q10_res) & (y <= preds + q90_res)) * 100.0)
        cov_b = float(np.mean((y >= base_q10) & (y <= base_q90)) * 100.0)
        res["model_80_coverage_pct"] = round(cov_m, 2)
        res["baseline_80_coverage_pct"] = round(cov_b, 2)
        res["model_interval_width"] = round(float(q90_res - q10_res), 4)
        res["baseline_interval_width"] = round(float(base_q90 - base_q10), 4)
        res["interval_narrower_than_baseline"] = bool((q90_res - q10_res) < (base_q90 - base_q10))
        res["coverage_in_75_85_band"] = bool(75.0 <= cov_m <= 85.0)
        boot_results[sname] = res

    # Also check creator-mean MAE (equal weight per creator vs post-weighted)
    llm_check = {
        "sample_file_exists": (PROC_DIR / "influencer_intel_llm_baseline_sample.csv").exists(),
        "sample_rows": len(llm_sample),
        "creator_split_counts": llm_sample["creator_split"].value_counts().to_dict(),
        "columns": list(llm_sample.columns),
        "has_llm_predictions": any(c in llm_sample.columns for c in ("predicted_target", "llm_predicted_target", "pred")),
        "prompt_template_exists": (BASE_DIR / "reports" / "influencer_intel" / "llm_baseline_prompt_template.txt").exists(),
    }

    # Check if h3_usual_views vs latest_10 usual_views affects unseen latest-3 evaluation
    # (Recompute what MAE would be if usual_views itself came from only 3 posts, strictly read-only)
    h3_only_errs_base, h3_only_errs_mod = [], []
    p_un_h3 = pipe.predict(make_h3_X(ds_ft_un))
    for i, (_, row) in enumerate(ds_ft_un.iterrows()):
        g = v_by_c[row["channel_id"]]
        cutoff = row["pred_dt"] - pd.Timedelta(days=7)
        elig3 = g[g["published_dt"] <= cutoff].iloc[-3:]
        u3 = float(np.median(elig3["views_num"].values))
        t3 = float(np.log((float(row["actual_views"]) + 1.0) / (u3 + 1.0)))
        h3_only_errs_base.append(abs(t3 - 0.0))
        h3_only_errs_mod.append(abs(t3 - float(p_un_h3[i])))

    stage3 = {
        "bootstrap_by_slice": boot_results,
        "unseen_latest_3_alt_target_check": {
            "note": "Read-only check if usual_views used only 3 posts instead of 10",
            "baseline_mae": round(float(np.mean(h3_only_errs_base)), 5),
            "model_mae": round(float(np.mean(h3_only_errs_mod)), 5),
        },
        "llm_baseline_audit": llm_check,
    }

    out = {"stage1_split_audit": stage1, "stage2_leakage_audit": stage2, "stage3_baseline_audit": stage3}
    out_path = COMP_DIR / "audit_metrics_evidence.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved {out_path}")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
