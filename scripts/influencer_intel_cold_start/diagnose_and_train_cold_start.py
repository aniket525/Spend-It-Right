"""Isolated Cold-Start Diagnosis, Development & Tuning Validation (k < 10 eligible earlier posts).

STRICT SAFETY & LEAKAGE RULES:
- Read-only with respect to ALL v1 assets, frozen v2 model, and locked final_test evaluations.
- Drops final_test rows IMMEDIATELY upon loading — ZERO final_test access!
- Uses ONLY training_creator + training (n=2,100) for fitting and
  training_creator + tuning (n=453) + 5-fold GroupKFold inside training for evaluation/selection.
- Saves artifacts strictly inside models/influencer_intel_cold_start/ and
  reports/influencer_intel_v2/cold_start_*.{json,csv}.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import QuantileRegressor, Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_v2"))
from build_v2_dataset import compute_hist_features, compute_text_features, validate_no_future_rows
from test_v2_safety import assert_clean_splits, assert_no_forbidden_features

PROC_VID = BASE_DIR / "data" / "processed" / "processed_videos.csv"
COMP_DIR = BASE_DIR / "reports" / "compliance"
DATA_V2 = BASE_DIR / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"
MODEL_V2_DIR = BASE_DIR / "models" / "influencer_intel_v2"
CS_MODEL_DIR = BASE_DIR / "models" / "influencer_intel_cold_start"
REP_DIR = BASE_DIR / "reports" / "influencer_intel_v2"
CS_MODEL_DIR.mkdir(parents=True, exist_ok=True)
REP_DIR.mkdir(parents=True, exist_ok=True)

RANDOM_SEED = 42
K_VALUES = [1, 2, 3, 5, 7, 9]
MIN_DOMAIN_CREATORS = 10

# Compact, tail-free cold-start feature sets (ZERO unstable skew/max/min/iqr/slope/trend!)
CS_COMPACT_NUM = [
    "log1p_duration_seconds", "is_short_le_60s", "is_short_le_180s", "is_long_ge_600s",
    "hist_frac_short60", "hist_frac_short180",
    "hist_log_dur_ratio", "hist_abs_log_dur_ratio",
    "hist_same_fmt60_shrunk_ratio", "hist_fmt_gap_same_minus_other",
    "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
    "hist_same_fmt180_shrunk_ratio",
    "description_missing", "title_length", "title_word_count",
    "hist_log_days_since_prev",
]

CS_FORMAT_ONLY_NUM = [
    "log1p_duration_seconds", "is_short_le_60s", "is_short_le_180s", "is_long_ge_600s",
    "hist_frac_short60", "hist_log_dur_ratio", "hist_abs_log_dur_ratio",
    "hist_same_fmt60_shrunk_ratio", "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
    "hist_same_fmt180_shrunk_ratio",
    "description_missing",
]

CS_NO_HIST_META_NUM = [
    "log1p_duration_seconds", "is_short_le_60s", "is_short_le_180s", "is_long_ge_600s",
    "description_missing", "title_length", "title_word_count",
]


def build_preprocessor(num_cols: list[str], cat_cols: list[str]) -> ColumnTransformer:
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", RobustScaler())]), num_cols),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("oh", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
    ], remainder="drop")


def build_truncated_frame(base_rows: pd.DataFrame, v_by_c: dict[str, pd.DataFrame], k: int) -> pd.DataFrame:
    """For each row in base_rows (training or tuning ONLY), build strictly causal features using latest k eligible earlier posts."""
    recs = []
    for _, row in base_rows.iterrows():
        cid = row["channel_id"]
        pred_dt = pd.Timestamp(row["prediction_date"])
        if pred_dt.tzinfo is None:
            pred_dt = pred_dt.tz_localize("UTC")
        cutoff = pred_dt - pd.Timedelta(days=7)
        g = v_by_c[cid]
        elig = g[g["published_dt"] <= cutoff]
        assert len(elig) >= k, f"Insufficient eligible history for {cid} k={k}"
        win = elig.iloc[-k:]
        validate_no_future_rows(win, pred_dt, lag_days=7)

        cur_dur = float(row["duration_seconds"]) if pd.notna(row["duration_seconds"]) else np.nan
        cur_s60 = (1.0 if cur_dur <= 60.0 else 0.0) if not np.isnan(cur_dur) else np.nan
        cur_s180 = (1.0 if cur_dur <= 180.0 else 0.0) if not np.isnan(cur_dur) else np.nan
        tf = compute_text_features(row["title_text"], row["desc_raw"])
        hf = compute_hist_features(
            win, pred_dt, cur_dur,
            tf["title_length"], tf["description_missing"], tf["description_length"],
            cur_s60, cur_s180, k, prefix="",
        )
        # Unbiased (ddof=1) log-view std for diagnostic & EB shrinkage
        lv = np.log1p(np.maximum(win["views_num"].values.astype(float), 0.0))
        std_ddof1 = float(np.std(lv, ddof=1)) if k >= 2 else np.nan

        recs.append({
            "video_id": row["video_id"],
            "channel_id": cid,
            "domain": row["domain"],
            "date_split": row["date_split"],
            "creator_split": row["creator_split"],
            "target": float(row["target"]),
            "k_hist": k,
            "duration_seconds": cur_dur,
            "log1p_duration_seconds": float(np.log1p(max(cur_dur, 0.0))) if not np.isnan(cur_dur) else np.nan,
            "is_short_le_60s": cur_s60,
            "is_short_le_180s": cur_s180,
            "is_long_ge_600s": (1.0 if cur_dur >= 600.0 else 0.0) if not np.isnan(cur_dur) else np.nan,
            "publication_hour": float(row["publication_hour"]),
            "hist_log_std_ddof1": std_ddof1,
            **tf,
            **hf,
        })
    return pd.DataFrame(recs)


def diagnose_h3_vs_h10(tu_h10: pd.DataFrame, tu_h3: pd.DataFrame, pipe_v2, cfg_v2: dict) -> dict:
    """Strictly on TUNING (never final_test): quantify why 3-post history destabilizes frozen v2."""
    feats_v2 = cfg_v2["numeric_features"] + cfg_v2["categorical_features"]
    diag_cols = [
        "hist_log_std_views", "hist_mad_log_views", "hist_iqr_log_views",
        "hist_skew_mean_minus_med", "hist_max_minus_med_log", "hist_med_minus_min_log",
        "hist_slope_log_ratio", "hist_ewma_log_ratio", "hist_recent1_log_ratio",
        "hist_abs_log_dur_ratio", "hist_same_fmt60_frac", "hist_fmt_gap_same_minus_other",
        "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
    ]
    feature_drift = {}
    for c in diag_cols:
        a = tu_h10[c].astype(float)
        b = tu_h3[c].astype(float)
        valid = a.notna() & b.notna()
        corr = float(np.corrcoef(a[valid], b[valid])[0, 1]) if valid.sum() > 2 and a[valid].std() > 0 and b[valid].std() > 0 else None
        feature_drift[c] = {
            "h10_mean": round(float(a.mean()), 4),
            "h3_mean": round(float(b.mean()), 4),
            "h10_std": round(float(a.std()), 4),
            "h3_std": round(float(b.std()), 4),
            "h3_nan_pct": round(float(b.isna().mean() * 100.0), 2),
            "h10_zero_pct": round(float((a == 0).mean() * 100.0), 2),
            "h3_zero_pct": round(float((b == 0).mean() * 100.0), 2),
            "pearson_corr_h10_h3": round(corr, 4) if corr is not None else None,
        }

    # Check frozen v2 predictions & PI scales on tuning h10 vs h3
    pi = cfg_v2["pi_calibration"]
    p10 = pipe_v2.predict(tu_h10[feats_v2])
    p3 = pipe_v2.predict(tu_h3[feats_v2])
    s10 = np.clip(pi["blend_a"] + pi["blend_b"] * tu_h10["hist_log_std_views"].fillna(0.7).values, 0.25, 3.0)
    s3 = np.clip(pi["blend_a"] + pi["blend_b"] * tu_h3["hist_log_std_views"].fillna(0.7).values, 0.25, 3.0)
    y = tu_h10["target"].values
    cov10 = float(np.mean((y >= p10 + pi["q10_scaled"] * s10) & (y <= p10 + pi["q90_scaled"] * s10)) * 100.0)
    cov3 = float(np.mean((y >= p3 + pi["q10_scaled"] * s3) & (y <= p3 + pi["q90_scaled"] * s3)) * 100.0)
    return {
        "split_used": "tuning_only (n=453, 79 creators) — ZERO final_test access",
        "std_ddof0_ratio_h3_over_h10": round(float(tu_h3["hist_log_std_views"].mean() / tu_h10["hist_log_std_views"].mean()), 4),
        "std_ddof1_ratio_h3_over_h10": round(float(tu_h3["hist_log_std_ddof1"].mean() / tu_h10["hist_log_std_views"].mean()), 4),
        "v2_h10_tuning_mae": round(float(mean_absolute_error(y, p10)), 5),
        "v2_h3_tuning_mae": round(float(mean_absolute_error(y, p3)), 5),
        "v2_h10_tuning_pred_std": round(float(np.std(p10)), 4),
        "v2_h3_tuning_pred_std": round(float(np.std(p3)), 4),
        "v2_h10_tuning_cov_pct": round(cov10, 2),
        "v2_h3_tuning_cov_pct": round(cov3, 2),
        "v2_h10_tuning_mean_width": round(float(np.mean((pi["q90_scaled"] - pi["q10_scaled"]) * s10)), 4),
        "v2_h3_tuning_mean_width": round(float(np.mean((pi["q90_scaled"] - pi["q10_scaled"]) * s3)), 4),
        "masked_h3_trend_nan_pct": round(float(tu_h3["hist_trend_3_vs_10"].isna().mean() * 100.0), 2),
        "masked_h3_recent3_nan_pct": round(float(tu_h3["hist_recent3_mean_ratio"].isna().mean() * 100.0), 2),
        "feature_drift": feature_drift,
    }


def compute_eb_scale(
    df_in: pd.DataFrame,
    k: int,
    global_var_prior: float,
    domain_var_priors: dict[str, float],
    nu0: float = 8.0,
) -> np.ndarray:
    """Empirical-Bayes conservative volatility estimator (strictly uses training priors, never future!)."""
    priors = np.array([domain_var_priors.get(d, global_var_prior) for d in df_in["domain"].values], dtype=float)
    if k < 2:
        return np.sqrt(priors)
    s1 = df_in["hist_log_std_ddof1"].fillna(np.sqrt(global_var_prior)).values
    dof = float(k - 1)
    post_var = (dof * (s1 ** 2) + nu0 * priors) / (dof + nu0)
    return np.sqrt(np.maximum(post_var, 0.25 ** 2))


def main():
    unseen_cids = set(pd.read_csv(COMP_DIR / "unseen_creators.csv")["channel_id"].astype(str).str.strip())
    raw_v2 = pd.read_csv(DATA_V2)

    # STRICT ISOLATION: DROP final_test IMMEDIATELY
    tr_base = raw_v2[(raw_v2["creator_split"] == "training_creator") & (raw_v2["date_split"] == "training")].copy().reset_index(drop=True)
    tu_base = raw_v2[(raw_v2["creator_split"] == "training_creator") & (raw_v2["date_split"] == "tuning")].copy().reset_index(drop=True)
    del raw_v2
    assert_clean_splits(tr_base, tu_base, unseen_cids)

    # Merge raw description text strictly for allowed training/tuning video_ids
    vids = pd.read_csv(PROC_VID)
    vids["published_dt"] = pd.to_datetime(vids["published_at"], utc=True, errors="coerce")
    vids["views_num"] = pd.to_numeric(vids["views"], errors="coerce")
    vids["likes_num"] = pd.to_numeric(vids["likes"], errors="coerce")
    vids["comments_num"] = pd.to_numeric(vids["comments"], errors="coerce")
    vids["duration_sec_num"] = pd.to_numeric(vids["duration_seconds"], errors="coerce")
    vids["title_len_num"] = vids["title"].fillna("").astype(str).str.len().astype(float)
    vids["desc_len_num"] = vids["description"].fillna("").astype(str).str.len().astype(float)
    vids["desc_miss_num"] = (vids["description"].isna() | (vids["description"].fillna("").astype(str).str.strip() == "")).astype(float)
    desc_map = dict(zip(vids["video_id"].astype(str), vids["description"]))
    tr_base["desc_raw"] = tr_base["video_id"].astype(str).map(desc_map)
    tu_base["desc_raw"] = tu_base["video_id"].astype(str).map(desc_map)

    # Restrict video lookup strictly to training_creator IDs (never even index unseen_creator or final_test!)
    allowed_cids = set(tr_base["channel_id"].unique()) | set(tu_base["channel_id"].unique())
    v_by_c = {cid: g.sort_values("published_dt") for cid, g in vids[vids["channel_id"].isin(allowed_cids)].groupby("channel_id")}

    # Load frozen v2 (READ-ONLY)
    pipe_v2 = joblib.load(MODEL_V2_DIR / "influencer_intel_v2_model.joblib")
    cfg_v2 = json.loads((MODEL_V2_DIR / "model_config_v2.json").read_text(encoding="utf-8"))
    feats_v2 = cfg_v2["numeric_features"] + cfg_v2["categorical_features"]
    pi_v2 = cfg_v2["pi_calibration"]

    # Build truncated history frames for k in [1, 2, 3, 5, 7, 9] strictly on training & tuning
    print("Building truncated training & tuning frames for k =", K_VALUES)
    tr_by_k = {k: build_truncated_frame(tr_base, v_by_c, k) for k in K_VALUES}
    tu_by_k = {k: build_truncated_frame(tu_base, v_by_c, k) for k in K_VALUES}

    # Diagnostic: tuning h10 vs h3
    diag = diagnose_h3_vs_h10(tu_base, tu_by_k[3], pipe_v2, cfg_v2)
    (REP_DIR / "cold_start_diagnostics_tuning.json").write_text(json.dumps(diag, indent=2), encoding="utf-8")
    print(f"Tuning diagnostic -> v2 h10 MAE={diag['v2_h10_tuning_mae']} (cov={diag['v2_h10_tuning_cov_pct']}%, width={diag['v2_h10_tuning_mean_width']})")
    print(f"Tuning diagnostic -> v2 h3  MAE={diag['v2_h3_tuning_mae']} (cov={diag['v2_h3_tuning_cov_pct']}%, width={diag['v2_h3_tuning_mean_width']})")
    print(f"std ddof=0 ratio (h3/h10) = {diag['std_ddof0_ratio_h3_over_h10']}, ddof=1 ratio = {diag['std_ddof1_ratio_h3_over_h10']}")

    # Compute conservative volatility priors STRICTLY from training split
    y_train = tr_base["target"].values
    global_var_prior = float(np.var(y_train, ddof=1))
    domain_creator_counts = tr_base.groupby("domain")["channel_id"].nunique().to_dict()
    domain_var_priors = {}
    for dom, cnt in domain_creator_counts.items():
        if cnt >= MIN_DOMAIN_CREATORS:
            domain_var_priors[dom] = float(np.var(tr_base.loc[tr_base["domain"] == dom, "target"].values, ddof=1))
    print(f"Global training variance prior: {global_var_prior:.4f} (std={np.sqrt(global_var_prior):.4f})")
    print(f"Domains with >={MIN_DOMAIN_CREATORS} training creators (using domain prior): {sorted(domain_var_priors.keys())}")

    # Baseline constant interval from training target
    base_q10, base_q90 = float(np.quantile(y_train, 0.10)), float(np.quantile(y_train, 0.90))
    base_wid = base_q90 - base_q10

    assert_no_forbidden_features(CS_COMPACT_NUM)
    assert_no_forbidden_features(CS_FORMAT_ONLY_NUM)
    assert_no_forbidden_features(CS_NO_HIST_META_NUM)

    # Fit dedicated fallback models strictly on training (POOLED across k=1..9 or per-k compact!)
    # Compare:
    #   F0: Frozen v2 direct (with v2's un-corrected PI)
    #   F1: Usual-result baseline (pred=0, training q10/q90)
    #   F2: Frozen v2 shrunk 0.5x + conservative global-prior PI
    #   F3: Compact cold-start Ridge_a100 (pooled across k in [1,2,3,5,7,9] from training!) + EB volatility conformal PI
    #   F4: Format-only cold-start Ridge_a100 (pooled across k in [1,2,3,5,7,9]) + EB volatility conformal PI
    #   F5: Format-only cold-start QuantileL1_a002 (pooled across k in [1,2,3,5,7,9]) + EB volatility conformal PI
    #   F6: No-history-metadata Ridge_a100 (duration + format + desc_missing + domain only!) + EB PI
    #   F7: F4 shrunk by k / (k + 4) + conservative EB volatility conformal PI (zero-tuning trainOOF cal)
    tr_pooled = pd.concat([tr_by_k[k] for k in [1, 3, 5, 7]], ignore_index=True)

    gkf = GroupKFold(n_splits=5)

    def fit_and_oof(num_cols: list[str], est, df_pool: pd.DataFrame, df_eval_k3: pd.DataFrame):
        cols = num_cols + ["domain"]
        p_full = Pipeline([("pre", build_preprocessor(num_cols, ["domain"])), ("reg", clone(est))])
        p_full.fit(df_pool[cols], df_pool["target"].values)
        # Compute OOF residuals STRICTLY on training k=3 rows to calibrate conformal multipliers (zero tuning peek!)
        oof_k3 = np.empty(len(df_eval_k3))
        for tri, vai in gkf.split(df_eval_k3, df_eval_k3["target"].values, groups=df_eval_k3["channel_id"].values):
            p_cv = Pipeline([("pre", build_preprocessor(num_cols, ["domain"])), ("reg", clone(est))])
            p_cv.fit(df_eval_k3.iloc[tri][cols], df_eval_k3.iloc[tri]["target"].values)
            oof_k3[vai] = p_cv.predict(df_eval_k3.iloc[vai][cols])
        return p_full, oof_k3

    m_f3, oof_f3 = fit_and_oof(CS_COMPACT_NUM, Ridge(alpha=100.0), tr_pooled, tr_by_k[3])
    m_f4, oof_f4 = fit_and_oof(CS_FORMAT_ONLY_NUM, Ridge(alpha=100.0), tr_pooled, tr_by_k[3])
    m_f5, oof_f5 = fit_and_oof(CS_FORMAT_ONLY_NUM, QuantileRegressor(quantile=0.5, alpha=0.02, solver="highs"), tr_pooled, tr_by_k[3])
    m_f6, oof_f6 = fit_and_oof(CS_NO_HIST_META_NUM, Ridge(alpha=100.0), tr_base, tr_by_k[3])

    # Pre-calibrate PI multipliers STRICTLY from training k=3 OOF residuals (never peeking at tuning!)
    def cal_eb_quantiles(y_oof: np.ndarray, p_oof: np.ndarray, df_oof: pd.DataFrame, nu0: float = 8.0) -> tuple[float, float]:
        s = compute_eb_scale(df_oof, 3, global_var_prior, domain_var_priors, nu0=nu0)
        z = (y_oof - p_oof) / s
        return float(np.quantile(z, 0.10)), float(np.quantile(z, 0.90))

    def cal_const_quantiles(y_oof: np.ndarray, p_oof: np.ndarray) -> tuple[float, float]:
        r = y_oof - p_oof
        return float(np.quantile(r, 0.10)), float(np.quantile(r, 0.90))

    q_eb_f3 = cal_eb_quantiles(tr_by_k[3]["target"].values, oof_f3, tr_by_k[3], nu0=8.0)
    q_eb_f4 = cal_eb_quantiles(tr_by_k[3]["target"].values, oof_f4, tr_by_k[3], nu0=8.0)
    q_eb_f5 = cal_eb_quantiles(tr_by_k[3]["target"].values, oof_f5, tr_by_k[3], nu0=8.0)
    q_eb_f6 = cal_eb_quantiles(tr_by_k[3]["target"].values, oof_f6, tr_by_k[3], nu0=8.0)
    q_const_f4 = cal_const_quantiles(tr_by_k[3]["target"].values, oof_f4)

    # Also compute conservative global EB PI quantiles for F2 / F7
    tr_s3_eb = compute_eb_scale(tr_by_k[3], 3, global_var_prior, domain_var_priors, nu0=8.0)
    q_eb_base = (
        float(np.quantile(tr_by_k[3]["target"].values / tr_s3_eb, 0.10)),
        float(np.quantile(tr_by_k[3]["target"].values / tr_s3_eb, 0.90)),
    )

    # Evaluate ALL methods across k in [1, 2, 3, 5, 7, 9] strictly on TUNING!
    eval_rows = []
    for k in K_VALUES:
        tu_k = tu_by_k[k]
        y_tu = tu_k["target"].values
        s_eb_tu = compute_eb_scale(tu_k, k, global_var_prior, domain_var_priors, nu0=8.0)

        p_v2_k = pipe_v2.predict(tu_k[feats_v2])
        s_v2_k = np.clip(pi_v2["blend_a"] + pi_v2["blend_b"] * tu_k["hist_log_std_views"].fillna(0.7).values, 0.25, 3.0)

        p_f3 = m_f3.predict(tu_k[CS_COMPACT_NUM + ["domain"]])
        p_f4 = m_f4.predict(tu_k[CS_FORMAT_ONLY_NUM + ["domain"]])
        p_f5 = m_f5.predict(tu_k[CS_FORMAT_ONLY_NUM + ["domain"]])
        p_f6 = m_f6.predict(tu_k[CS_NO_HIST_META_NUM + ["domain"]])
        w_shrink = float(k / (k + 4.0))
        p_f7 = w_shrink * p_f4
        # Recompute shrunk OOF scale for F7 conservatively using blend of q_eb_f4 and q_eb_base
        q_f7 = (w_shrink * q_eb_f4[0] + (1 - w_shrink) * q_eb_base[0], w_shrink * q_eb_f4[1] + (1 - w_shrink) * q_eb_base[1])

        base_mae = float(mean_absolute_error(y_tu, np.zeros_like(y_tu)))
        specs = [
            ("F0_frozen_v2_direct", p_v2_k, p_v2_k + pi_v2["q10_scaled"] * s_v2_k, p_v2_k + pi_v2["q90_scaled"] * s_v2_k),
            ("F1_usual_baseline", np.zeros_like(y_tu), np.full_like(y_tu, base_q10), np.full_like(y_tu, base_q90)),
            ("F2_v2_shrunk_0p5_EB_PI", 0.5 * p_v2_k, 0.5 * p_v2_k + q_eb_base[0] * s_eb_tu, 0.5 * p_v2_k + q_eb_base[1] * s_eb_tu),
            ("F3_compact_ridge_EB_PI", p_f3, p_f3 + q_eb_f3[0] * s_eb_tu, p_f3 + q_eb_f3[1] * s_eb_tu),
            ("F4_format_only_ridge_EB_PI", p_f4, p_f4 + q_eb_f4[0] * s_eb_tu, p_f4 + q_eb_f4[1] * s_eb_tu),
            ("F4c_format_only_ridge_constPI", p_f4, p_f4 + q_const_f4[0], p_f4 + q_const_f4[1]),
            ("F5_format_only_L1_EB_PI", p_f5, p_f5 + q_eb_f5[0] * s_eb_tu, p_f5 + q_eb_f5[1] * s_eb_tu),
            ("F6_no_hist_meta_ridge_EB_PI", p_f6, p_f6 + q_eb_f6[0] * s_eb_tu, p_f6 + q_eb_f6[1] * s_eb_tu),
            ("F7_format_shrunk_k_EB_PI", p_f7, p_f7 + q_f7[0] * s_eb_tu, p_f7 + q_f7[1] * s_eb_tu),
        ]
        for mname, pr, lo, hi in specs:
            mae = float(mean_absolute_error(y_tu, pr))
            cov = float(np.mean((y_tu >= lo) & (y_tu <= hi)) * 100.0)
            wid = float(np.mean(hi - lo))
            eval_rows.append({
                "k_hist": k,
                "method": mname,
                "n_posts": len(y_tu),
                "n_creators": int(tu_k["channel_id"].nunique()),
                "mae": round(mae, 5),
                "baseline_mae": round(base_mae, 5),
                "imp_vs_base": round(base_mae - mae, 5),
                "pct_imp_vs_base": round((base_mae - mae) / base_mae * 100.0, 3),
                "cov_80_pct": round(cov, 2),
                "mean_width_80": round(wid, 4),
                "in_75_85_band": bool(75.0 <= cov <= 85.0),
                "narrower_than_base": bool(wid < base_wid),
            })

    eval_df = pd.DataFrame(eval_rows)
    eval_df.to_csv(REP_DIR / "cold_start_tuning_comparison.csv", index=False)

    # Aggregate summary across k in [1,2,3,5,7,9]
    agg = eval_df.groupby("method").agg(
        mean_mae=("mae", "mean"),
        mean_imp_pct=("pct_imp_vs_base", "mean"),
        min_cov=("cov_80_pct", "min"),
        max_cov=("cov_80_pct", "max"),
        mean_cov=("cov_80_pct", "mean"),
        mean_width=("mean_width_80", "mean"),
        all_k_in_75_85=("in_75_85_band", "all"),
        k3_mae=("mae", lambda s: float(s.iloc[K_VALUES.index(3)])),
        k3_cov=("cov_80_pct", lambda s: float(s.iloc[K_VALUES.index(3)])),
        k3_width=("mean_width_80", lambda s: float(s.iloc[K_VALUES.index(3)])),
    ).reset_index().sort_values(["all_k_in_75_85", "mean_mae"], ascending=[False, True])
    agg.to_csv(REP_DIR / "cold_start_tuning_summary.csv", index=False)

    print("\n=== COLD-START TUNING SUMMARY ACROSS k in [1, 2, 3, 5, 7, 9] ===")
    print(agg.to_string(index=False))

    # Pick best method that satisfies ALL k coverage in [75, 85] strictly on tuning!
    eligible = agg[agg["all_k_in_75_85"]]
    best_method = str(eligible.iloc[0]["method"]) if len(eligible) > 0 else "F1_usual_baseline"
    print(f"\nSelected cold-start fallback (strictly by tuning coverage+MAE): {best_method}")

    # Save standalone cold-start model bundle (never touches v1 or frozen v2!)
    bundle = {
        "F3_compact_ridge_EB_PI": {"pipe": m_f3, "num_cols": CS_COMPACT_NUM, "q_eb": q_eb_f3},
        "F4_format_only_ridge_EB_PI": {"pipe": m_f4, "num_cols": CS_FORMAT_ONLY_NUM, "q_eb": q_eb_f4, "q_const": q_const_f4},
        "F5_format_only_L1_EB_PI": {"pipe": m_f5, "num_cols": CS_FORMAT_ONLY_NUM, "q_eb": q_eb_f5},
        "F6_no_hist_meta_ridge_EB_PI": {"pipe": m_f6, "num_cols": CS_NO_HIST_META_NUM, "q_eb": q_eb_f6},
        "global_var_prior": global_var_prior,
        "domain_var_priors": domain_var_priors,
        "nu0": 8.0,
        "q_eb_base": q_eb_base,
        "base_q10": base_q10,
        "base_q90": base_q90,
        "selected_method": best_method,
    }
    joblib.dump(bundle, CS_MODEL_DIR / "cold_start_fallback_bundle.joblib")
    cfg_out = {
        "selected_method": best_method,
        "final_test_used": False,
        "k_values_tested": K_VALUES,
        "min_domain_creators_for_prior": MIN_DOMAIN_CREATORS,
        "domains_with_domain_prior": sorted(domain_var_priors.keys()),
        "global_var_prior": round(global_var_prior, 6),
        "global_std_prior": round(float(np.sqrt(global_var_prior)), 6),
        "nu0_pseudocount": 8.0,
        "q_eb_by_method": {
            "F3": [round(x, 6) for x in q_eb_f3],
            "F4": [round(x, 6) for x in q_eb_f4],
            "F4c_const": [round(x, 6) for x in q_const_f4],
            "F5": [round(x, 6) for x in q_eb_f5],
            "F6": [round(x, 6) for x in q_eb_f6],
            "base_eb": [round(x, 6) for x in q_eb_base],
        },
        "base_train_interval": [round(base_q10, 6), round(base_q90, 6)],
        "bundle_sha256": hashlib.sha256((CS_MODEL_DIR / "cold_start_fallback_bundle.joblib").read_bytes()).hexdigest(),
    }
    (CS_MODEL_DIR / "cold_start_config.json").write_text(json.dumps(cfg_out, indent=2), encoding="utf-8")
    print("Saved cold-start bundle & config to models/influencer_intel_cold_start/")


if __name__ == "__main__":
    main()
