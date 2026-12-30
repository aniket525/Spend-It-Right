"""Stage 3: Controlled Training, Feature/Model Ablation, and PI Method Comparison for Influencer Intel v2.

STRICT LEAKAGE DISCIPLINE:
- final_test rows are dropped IMMEDIATELY after loading and NEVER read or inspected.
- All fitting happens strictly on training_creator + training rows (n=2,100).
- All selection/ablation/calibration evaluation happens strictly on training_creator + tuning rows (n=453)
  plus 5-fold creator-grouped CV inside training.
- Does NOT touch any v1 files.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import HuberRegressor, QuantileRegressor, Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_v2_safety import assert_clean_splits, assert_no_forbidden_features

BASE_DIR = Path(__file__).resolve().parent.parent.parent
COMP_DIR = BASE_DIR / "reports" / "compliance"
DATA_V2 = BASE_DIR / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"
REP_DIR = BASE_DIR / "reports" / "influencer_intel_v2"
MODEL_DIR = BASE_DIR / "models" / "influencer_intel_v2"
REP_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

RANDOM_SEED = 42

# ---- Feature Set Definitions (strictly causal, zero forbidden features) ----
FS1_V1_NUM = [
    "duration_seconds", "title_length", "title_word_count", "description_missing",
    "description_length", "description_word_count", "publication_month", "publication_hour",
    "hist_log_median_views", "hist_log_mean_views", "hist_log_std_views", "hist_trend_3_vs_10",
    "hist_median_like_rate", "hist_median_engagement_rate", "hist_days_since_prev_post",
    "hist_upload_freq_per_week",
]
FS1_V1_CAT = ["domain", "publication_weekday"]

FS2_SCALEFREE_NUM = [
    "duration_seconds", "title_length", "title_word_count", "description_missing",
    "description_length", "description_word_count", "publication_hour",
    "hist_iqr_log_views", "hist_mad_log_views", "hist_skew_mean_minus_med",
    "hist_max_minus_med_log", "hist_med_minus_min_log", "hist_log_std_views",
    "hist_recent1_log_ratio", "hist_recent3_mean_ratio", "hist_ewma_log_ratio",
    "hist_slope_log_ratio", "hist_trend_3_vs_10", "hist_pct_above_1p5x", "hist_pct_below_0p5x",
    "hist_median_like_rate", "hist_median_engagement_rate", "hist_like_rate_recent_ratio",
    "hist_log_days_since_prev", "hist_log_upload_freq_wk", "hist_gap_ratio_vs_hist",
    "hist_n_elig_log",
]

FS3_FORMAT_EXTRA = [
    "log1p_duration_seconds", "is_short_le_60s", "is_short_le_180s", "is_long_ge_600s",
    "hist_frac_short60", "hist_frac_short180", "hist_std_log_dur",
    "hist_log_dur_ratio", "hist_abs_log_dur_ratio",
    "hist_same_fmt60_med_ratio", "hist_same_fmt60_frac", "hist_same_fmt60_shrunk_ratio",
    "hist_fmt_gap_same_minus_other", "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
    "hist_same_fmt180_shrunk_ratio",
]

FS4_TEXT_TIME_EXTRA = [
    "title_has_question", "title_has_exclamation", "title_has_number",
    "title_caps_ratio", "title_hashtag_count", "title_has_shorts_tag",
    "title_has_non_ascii", "title_pipe_or_colon",
    "desc_hashtag_count", "desc_link_count", "desc_has_shorts_tag",
    "rel_title_len", "rel_desc_miss", "log_desc_len_ratio",
    "pub_hour_sin", "pub_hour_cos", "pub_dow_sin", "pub_dow_cos",
    "is_weekend", "pub_month_sin", "pub_month_cos",
]

FS5_COMPACT_CORE_NUM = [
    "hist_skew_mean_minus_med", "hist_mad_log_views", "hist_log_std_views",
    "hist_ewma_log_ratio", "hist_recent1_log_ratio", "hist_trend_3_vs_10",
    "hist_log_days_since_prev", "hist_gap_ratio_vs_hist",
    "log1p_duration_seconds", "is_short_le_60s", "hist_frac_short60",
    "hist_log_dur_ratio", "hist_abs_log_dur_ratio",
    "hist_same_fmt60_shrunk_ratio", "hist_fmt_gap_same_minus_other",
    "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
    "hist_same_fmt180_shrunk_ratio",
    "description_missing", "rel_desc_miss", "title_has_shorts_tag",
]

FEATURE_SETS = {
    "FS1_v1_baseline": (FS1_V1_NUM, FS1_V1_CAT, False),
    "FS2_scalefree_hist": (FS2_SCALEFREE_NUM, ["domain"], False),
    "FS3_plus_format": (FS2_SCALEFREE_NUM + FS3_FORMAT_EXTRA, ["domain"], False),
    "FS4_plus_text_time": (FS2_SCALEFREE_NUM + FS3_FORMAT_EXTRA + FS4_TEXT_TIME_EXTRA, ["domain"], False),
    "FS5_compact_core": (FS5_COMPACT_CORE_NUM, ["domain"], False),
    "FS6_plus_tfidf": (FS2_SCALEFREE_NUM + FS3_FORMAT_EXTRA + FS4_TEXT_TIME_EXTRA, ["domain"], True),
}


def build_preprocessor(num_cols: list[str], cat_cols: list[str], use_tfidf: bool) -> ColumnTransformer:
    num_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", RobustScaler()),
    ])
    cat_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    transformers = [
        ("num", num_pipe, num_cols),
        ("cat", cat_pipe, cat_cols),
    ]
    if use_tfidf:
        transformers.append((
            "tfidf",
            TfidfVectorizer(max_features=150, min_df=10, ngram_range=(1, 2), sublinear_tf=True),
            "title_text",
        ))
    return ColumnTransformer(transformers=transformers, remainder="drop", sparse_threshold=0.0)


def make_candidates() -> dict:
    return {
        "Ridge_a10": Ridge(alpha=10.0),
        "Ridge_a100": Ridge(alpha=100.0),
        "Huber_a10": HuberRegressor(alpha=10.0, epsilon=1.35, max_iter=500),
        "Huber_a50": HuberRegressor(alpha=50.0, epsilon=1.15, max_iter=500),
        "QuantileL1_a001": QuantileRegressor(quantile=0.5, alpha=0.01, solver="highs"),
        "QuantileL1_a003": QuantileRegressor(quantile=0.5, alpha=0.03, solver="highs"),
        "HGB_L1_d3": HistGradientBoostingRegressor(
            loss="absolute_error", max_iter=150, max_depth=3, learning_rate=0.03,
            min_samples_leaf=40, l2_regularization=5.0, random_state=RANDOM_SEED,
        ),
        "HGB_L1_d4": HistGradientBoostingRegressor(
            loss="absolute_error", max_iter=180, max_depth=4, learning_rate=0.03,
            min_samples_leaf=30, l2_regularization=5.0, random_state=RANDOM_SEED,
        ),
        "RF_L1_d6": RandomForestRegressor(
            criterion="absolute_error", n_estimators=200, max_depth=6,
            min_samples_leaf=20, random_state=RANDOM_SEED, n_jobs=-1,
        ),
    }


def creator_bootstrap_ci(sub_df: pd.DataFrame, preds: np.ndarray, n_boot: int = 1000, seed: int = 42) -> dict:
    tmp = pd.DataFrame({
        "channel_id": sub_df["channel_id"].values,
        "abs_err_base": np.abs(sub_df["target"].values),
        "abs_err_model": np.abs(sub_df["target"].values - preds),
    })
    by_c = tmp.groupby("channel_id").agg(n=("abs_err_base", "size"), sb=("abs_err_base", "sum"), sm=("abs_err_model", "sum"))
    cn, cb, cm = by_c["n"].values, by_c["sb"].values, by_c["sm"].values
    k = len(cn)
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot)
    for b in range(n_boot):
        idx = rng.integers(0, k, size=k)
        tot = cn[idx].sum()
        diffs[b] = (cb[idx].sum() - cm[idx].sum()) / tot
    return {
        "ci_95_low": round(float(np.quantile(diffs, 0.025)), 5),
        "ci_95_high": round(float(np.quantile(diffs, 0.975)), 5),
        "ci_strictly_above_zero": bool(np.quantile(diffs, 0.025) > 0.0),
    }


def evaluate_pi_methods(
    train_df: pd.DataFrame,
    tune_df: pd.DataFrame,
    best_pipe: Pipeline,
    best_cols: list[str],
    oof_train_preds: np.ndarray,
    tune_preds: np.ndarray,
    num_cols: list[str],
    cat_cols: list[str],
    use_tfidf: bool,
) -> tuple[pd.DataFrame, dict]:
    """Compare prediction interval methods using 5-fold GroupKFold OOF on tuning creators (no circular eval!)."""
    y_train = train_df["target"].values
    y_tune = tune_df["target"].values
    r_train_oof = y_train - oof_train_preds
    r_tune = y_tune - tune_preds

    # Reference baseline intervals
    base_tr_q10, base_tr_q90 = float(np.quantile(y_train, 0.10)), float(np.quantile(y_train, 0.90))
    base_tr_width = base_tr_q90 - base_tr_q10
    base_tu_q10, base_tu_q90 = float(np.quantile(y_tune, 0.10)), float(np.quantile(y_tune, 0.90))
    base_tu_width = base_tu_q90 - base_tu_q10

    # Fit volatility scale models STRICTLY on training OOF residuals (never tuning!)
    vol_cols = [
        "hist_log_std_views", "hist_mad_log_views", "hist_iqr_log_views",
        "hist_abs_log_dur_ratio", "hist_fmt_switch_to_short60", "hist_fmt_switch_to_long60",
        "is_short_le_60s", "hist_log_days_since_prev", "hist_n_elig_log",
        "hist_max_minus_med_log", "hist_med_minus_min_log",
    ]
    abs_r_train = np.abs(r_train_oof)
    scale_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", RobustScaler()),
        ("reg", Ridge(alpha=50.0)),
    ])
    scale_pipe.fit(train_df[vol_cols], np.log(abs_r_train + 0.15))

    def get_scale(df_in: pd.DataFrame, mode: str) -> np.ndarray:
        if mode == "const":
            return np.ones(len(df_in))
        if mode == "std":
            return np.clip(df_in["hist_log_std_views"].fillna(0.7).values, 0.25, 2.5)
        if mode == "mad":
            return np.clip(df_in["hist_mad_log_views"].fillna(0.45).values, 0.20, 2.5)
        if mode == "blend_std":
            # a + b * std fit on training OOF |r|
            x = df_in["hist_log_std_views"].fillna(0.7).values
            return np.clip(blend_a + blend_b * x, 0.25, 3.0)
        if mode == "scale_model":
            raw = np.exp(scale_pipe.predict(df_in[vol_cols])) - 0.15
            return np.clip(raw, 0.20, 3.0)
        raise ValueError(mode)

    # Fit linear blend_std strictly on training OOF
    x_tr = train_df["hist_log_std_views"].fillna(0.7).values
    A = np.vstack([np.ones_like(x_tr), x_tr]).T
    coef, _, _, _ = np.linalg.lstsq(A, abs_r_train, rcond=None)
    blend_a, blend_b = float(max(coef[0], 0.10)), float(max(coef[1], 0.05))

    # Direct quantile GBDT (fit strictly on training)
    q10_pipe = Pipeline([
        ("preprocessor", build_preprocessor(num_cols, cat_cols, use_tfidf)),
        ("regressor", HistGradientBoostingRegressor(
            loss="quantile", quantile=0.10, max_iter=150, max_depth=3,
            learning_rate=0.03, min_samples_leaf=40, l2_regularization=5.0, random_state=RANDOM_SEED,
        )),
    ])
    q90_pipe = Pipeline([
        ("preprocessor", build_preprocessor(num_cols, cat_cols, use_tfidf)),
        ("regressor", HistGradientBoostingRegressor(
            loss="quantile", quantile=0.90, max_iter=150, max_depth=3,
            learning_rate=0.03, min_samples_leaf=40, l2_regularization=5.0, random_state=RANDOM_SEED,
        )),
    ])
    q10_pipe.fit(train_df[best_cols], y_train)
    q90_pipe.fit(train_df[best_cols], y_train)
    tu_q10_raw = q10_pipe.predict(tune_df[best_cols])
    tu_q90_raw = np.maximum(q90_pipe.predict(tune_df[best_cols]), tu_q10_raw + 0.05)

    # 5-fold GroupKFold on tuning creators for unbiased PI method comparison
    gkf = GroupKFold(n_splits=5)
    tu_groups = tune_df["channel_id"].values

    methods = [
        ("const_asym", "const", "asym"),
        ("const_sym", "const", "sym"),
        ("vol_std_asym", "std", "asym"),
        ("vol_mad_asym", "mad", "asym"),
        ("vol_blend_std_asym", "blend_std", "asym"),
        ("vol_blend_std_sym", "blend_std", "sym"),
        ("scale_model_asym", "scale_model", "asym"),
        ("scale_model_sym", "scale_model", "sym"),
        ("direct_quantile_gbdt_cqr", "cqr", "cqr"),
    ]

    pi_rows = []
    # Add baselines
    cov_base_tr = float(np.mean((y_tune >= base_tr_q10) & (y_tune <= base_tr_q90)) * 100.0)
    pi_rows.append({
        "method": "BASELINE_train_quantiles",
        "oof_tune_coverage_pct": round(cov_base_tr, 2),
        "oof_tune_mean_width": round(base_tr_width, 4),
        "narrower_than_base_tr": False,
        "in_75_85_band": bool(75.0 <= cov_base_tr <= 85.0),
    })

    fitted_artifacts = {
        "blend_a": blend_a,
        "blend_b": blend_b,
        "vol_cols": vol_cols,
        "baseline_train_q10": base_tr_q10,
        "baseline_train_q90": base_tr_q90,
        "baseline_tune_q10": base_tu_q10,
        "baseline_tune_q90": base_tu_q90,
        "scale_pipe": scale_pipe,
        "q10_pipe": q10_pipe,
        "q90_pipe": q90_pipe,
        "calibrations": {},
    }

    for name, smode, cmode in methods:
        lo_oof = np.empty(len(tune_df))
        hi_oof = np.empty(len(tune_df))
        if smode == "cqr":
            for cal_i, val_i in gkf.split(tune_df, y_tune, groups=tu_groups):
                scores_cal = np.maximum(tu_q10_raw[cal_i] - y_tune[cal_i], y_tune[cal_i] - tu_q90_raw[cal_i])
                c = float(np.quantile(scores_cal, 0.80))
                lo_oof[val_i] = tu_q10_raw[val_i] - c
                hi_oof[val_i] = tu_q90_raw[val_i] + c
            full_scores = np.maximum(tu_q10_raw - y_tune, y_tune - tu_q90_raw)
            fitted_artifacts["calibrations"][name] = {"type": "cqr", "c": float(np.quantile(full_scores, 0.80))}
        else:
            s_tu = get_scale(tune_df, smode)
            z_tu = r_tune / s_tu
            for cal_i, val_i in gkf.split(tune_df, y_tune, groups=tu_groups):
                if cmode == "asym":
                    q10 = float(np.quantile(z_tu[cal_i], 0.10))
                    q90 = float(np.quantile(z_tu[cal_i], 0.90))
                else:
                    q80 = float(np.quantile(np.abs(z_tu[cal_i]), 0.80))
                    q10, q90 = -q80, q80
                lo_oof[val_i] = tune_preds[val_i] + q10 * s_tu[val_i]
                hi_oof[val_i] = tune_preds[val_i] + q90 * s_tu[val_i]
            if cmode == "asym":
                fitted_artifacts["calibrations"][name] = {
                    "type": "scaled", "scale_mode": smode, "conf_mode": cmode,
                    "q10": float(np.quantile(z_tu, 0.10)), "q90": float(np.quantile(z_tu, 0.90)),
                }
            else:
                q80f = float(np.quantile(np.abs(z_tu), 0.80))
                fitted_artifacts["calibrations"][name] = {
                    "type": "scaled", "scale_mode": smode, "conf_mode": cmode,
                    "q10": -q80f, "q90": q80f,
                }

        cov = float(np.mean((y_tune >= lo_oof) & (y_tune <= hi_oof)) * 100.0)
        wid = float(np.mean(hi_oof - lo_oof))
        pi_rows.append({
            "method": name,
            "oof_tune_coverage_pct": round(cov, 2),
            "oof_tune_mean_width": round(wid, 4),
            "narrower_than_base_tr": bool(wid < base_tr_width),
            "in_75_85_band": bool(75.0 <= cov <= 85.0),
        })

    # Also evaluate using training OOF calibration (strictly zero tuning!) for top scale methods
    for smode in ["const", "blend_std", "scale_model"]:
        s_tr = get_scale(train_df, smode)
        s_tu = get_scale(tune_df, smode)
        z_tr = r_train_oof / s_tr
        q10 = float(np.quantile(z_tr, 0.10))
        q90 = float(np.quantile(z_tr, 0.90))
        lo = tune_preds + q10 * s_tu
        hi = tune_preds + q90 * s_tu
        cov = float(np.mean((y_tune >= lo) & (y_tune <= hi)) * 100.0)
        wid = float(np.mean(hi - lo))
        nm = f"{smode}_asym_trainOOF_cal"
        fitted_artifacts["calibrations"][nm] = {
            "type": "scaled", "scale_mode": smode, "conf_mode": "asym_trainOOF",
            "q10": q10, "q90": q90,
        }
        pi_rows.append({
            "method": nm,
            "oof_tune_coverage_pct": round(cov, 2),
            "oof_tune_mean_width": round(wid, 4),
            "narrower_than_base_tr": bool(wid < base_tr_width),
            "in_75_85_band": bool(75.0 <= cov <= 85.0),
        })

    return pd.DataFrame(pi_rows).sort_values(["in_75_85_band", "oof_tune_mean_width"], ascending=[False, True]), fitted_artifacts


def main():
    unseen_cids = set(pd.read_csv(COMP_DIR / "unseen_creators.csv")["channel_id"].astype(str).str.strip())
    raw_df = pd.read_csv(DATA_V2)

    # STRICT ISOLATION: DROP final_test IMMEDIATELY AND NEVER TOUCH IT
    train_df = raw_df[(raw_df["creator_split"] == "training_creator") & (raw_df["date_split"] == "training")].copy().reset_index(drop=True)
    tune_df = raw_df[(raw_df["creator_split"] == "training_creator") & (raw_df["date_split"] == "tuning")].copy().reset_index(drop=True)
    del raw_df

    assert_clean_splits(train_df, tune_df, unseen_cids)
    y_train = train_df["target"].values
    y_tune = tune_df["target"].values
    base_tr_mae = float(mean_absolute_error(y_train, np.zeros_like(y_train)))
    base_tu_mae = float(mean_absolute_error(y_tune, np.zeros_like(y_tune)))

    print(f"Loaded strictly isolated splits: train={len(train_df)} ({train_df['channel_id'].nunique()} creators), tune={len(tune_df)} ({tune_df['channel_id'].nunique()} creators)")
    print(f"Usual-result baseline MAE -> train: {base_tr_mae:.5f}, tune: {base_tu_mae:.5f}")

    gkf = GroupKFold(n_splits=5)
    groups = train_df["channel_id"].values
    candidates = make_candidates()

    results = [{
        "feature_set": "NONE",
        "model": "UsualResultBaseline(0)",
        "n_features": 0,
        "train_mae": round(base_tr_mae, 5),
        "cv_mae": round(base_tr_mae, 5),
        "tuning_mae": round(base_tu_mae, 5),
        "tune_imp_vs_base": 0.0,
        "tune_pct_imp": 0.0,
        "tune_ci_95_low": 0.0,
        "tune_ci_95_high": 0.0,
        "tune_ci_gt_0": False,
    }]

    best_score = (1e9, "")
    best_bundle = None
    top_oof_preds = {}
    top_tune_preds = {}

    for fs_name, (num_cols, cat_cols, use_tfidf) in FEATURE_SETS.items():
        cols = num_cols + cat_cols + (["title_text"] if use_tfidf else [])
        assert_no_forbidden_features(num_cols + cat_cols)

        for m_name, est in candidates.items():
            # Skip slow RF_L1 on tfidf
            if m_name == "RF_L1_d6" and use_tfidf:
                continue

            # 5-fold GroupKFold OOF on training
            oof = np.empty(len(train_df))
            for tr_i, va_i in gkf.split(train_df, y_train, groups=groups):
                p_cv = Pipeline([
                    ("preprocessor", build_preprocessor(num_cols, cat_cols, use_tfidf)),
                    ("regressor", clone(est)),
                ])
                p_cv.fit(train_df.iloc[tr_i][cols], y_train[tr_i])
                oof[va_i] = p_cv.predict(train_df.iloc[va_i][cols])
            cv_mae = float(mean_absolute_error(y_train, oof))

            # Fit full training model and evaluate on tuning
            pipe = Pipeline([
                ("preprocessor", build_preprocessor(num_cols, cat_cols, use_tfidf)),
                ("regressor", clone(est)),
            ])
            pipe.fit(train_df[cols], y_train)
            tr_pred = pipe.predict(train_df[cols])
            tu_pred = pipe.predict(tune_df[cols])
            tr_mae = float(mean_absolute_error(y_train, tr_pred))
            tu_mae = float(mean_absolute_error(y_tune, tu_pred))
            imp = base_tu_mae - tu_mae
            ci = creator_bootstrap_ci(tune_df, tu_pred, n_boot=1000, seed=RANDOM_SEED)

            results.append({
                "feature_set": fs_name,
                "model": m_name,
                "n_features": len(num_cols) + len(cat_cols) + (1 if use_tfidf else 0),
                "train_mae": round(tr_mae, 5),
                "cv_mae": round(cv_mae, 5),
                "tuning_mae": round(tu_mae, 5),
                "tune_imp_vs_base": round(imp, 5),
                "tune_pct_imp": round(imp / base_tu_mae * 100.0, 3),
                "tune_ci_95_low": ci["ci_95_low"],
                "tune_ci_95_high": ci["ci_95_high"],
                "tune_ci_gt_0": ci["ci_strictly_above_zero"],
            })
            key = f"{fs_name}__{m_name}"
            top_oof_preds[key] = oof
            top_tune_preds[key] = tu_pred
            if tu_mae < best_score[0]:
                best_score = (tu_mae, key)
                best_bundle = (fs_name, m_name, num_cols, cat_cols, use_tfidf, cols, pipe, oof, tu_pred, cv_mae, tu_mae)

    res_df = pd.DataFrame(results).sort_values("tuning_mae")
    res_df.to_csv(REP_DIR / "tuning_ablation_results.csv", index=False)

    print("\n=== TOP 15 TUNING ABLATION RESULTS ===")
    print(res_df.head(15).to_string(index=False))
    print("\n=== TOP 8 BY 5-FOLD GROUPKFOLD CV MAE (training only) ===")
    print(res_df[res_df["model"] != "UsualResultBaseline(0)"].sort_values("cv_mae").head(8).to_string(index=False))

    # Select best single model by tuning_mae (also inspect simple blend with best CV model)
    fs_name, m_name, num_cols, cat_cols, use_tfidf, cols, best_pipe, best_oof, best_tu, best_cv_mae, best_tu_mae = best_bundle

    # Check best-CV model and simple 50/50 blend (strictly inside tuning + CV)
    ml_df = res_df[res_df["model"] != "UsualResultBaseline(0)"]
    top_cv_row = ml_df.sort_values("cv_mae").iloc[0]
    top_cv_key = f"{top_cv_row['feature_set']}__{top_cv_row['model']}"
    blend_tu_mae = None
    blend_cv_mae = None
    if top_cv_key != best_score[1]:
        b_oof = 0.5 * best_oof + 0.5 * top_oof_preds[top_cv_key]
        b_tu = 0.5 * best_tu + 0.5 * top_tune_preds[top_cv_key]
        blend_cv_mae = float(mean_absolute_error(y_train, b_oof))
        blend_tu_mae = float(mean_absolute_error(y_tune, b_tu))
        print(f"\n50/50 blend ({best_score[1]} + {top_cv_key}) -> cv_mae={blend_cv_mae:.5f}, tuning_mae={blend_tu_mae:.5f}")

    # Evaluate PI methods on selected best_pipe
    pi_df, pi_artifacts = evaluate_pi_methods(
        train_df, tune_df, best_pipe, cols, best_oof, best_tu, num_cols, cat_cols, use_tfidf
    )
    pi_df.to_csv(REP_DIR / "pi_method_comparison.csv", index=False)
    print(f"\n=== PI METHOD COMPARISON FOR {best_score[1]} ===")
    print(pi_df.to_string(index=False))

    # Verify best_pipe was NOT mutated and matches saved tuning predictions identically
    assert np.allclose(best_pipe.predict(tune_df[cols]), best_tu, atol=1e-9), "Saved best_pipe prediction mismatch!"

    # Save candidate artifacts for Stage 4 freeze (NOT frozen yet)
    joblib.dump(best_pipe, MODEL_DIR / "candidate_v2_model.joblib")
    reloaded = joblib.load(MODEL_DIR / "candidate_v2_model.joblib")
    assert np.allclose(reloaded.predict(tune_df[cols]), best_tu, atol=1e-9), "Reloaded model prediction mismatch!"
    joblib.dump(pi_artifacts, MODEL_DIR / "candidate_v2_pi_artifacts.joblib")
    summary = {
        "best_key": best_score[1],
        "feature_set": fs_name,
        "model": m_name,
        "num_cols": num_cols,
        "cat_cols": cat_cols,
        "use_tfidf": use_tfidf,
        "train_rows": len(train_df),
        "tune_rows": len(tune_df),
        "baseline_train_mae": round(base_tr_mae, 5),
        "baseline_tune_mae": round(base_tu_mae, 5),
        "best_cv_mae": round(best_cv_mae, 5),
        "best_tune_mae": round(best_tu_mae, 5),
        "best_tune_imp_vs_base": round(base_tu_mae - best_tu_mae, 5),
        "best_tune_pct_imp": round((base_tu_mae - best_tu_mae) / base_tu_mae * 100.0, 3),
        "top_cv_key": top_cv_key,
        "top_cv_mae": float(top_cv_row["cv_mae"]),
        "top_cv_tune_mae": float(top_cv_row["tuning_mae"]),
        "blend_cv_mae": round(blend_cv_mae, 5) if blend_cv_mae is not None else None,
        "blend_tune_mae": round(blend_tu_mae, 5) if blend_tu_mae is not None else None,
    }
    with open(REP_DIR / "tuning_selection_candidate.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("\nSaved candidate summary to reports/influencer_intel_v2/tuning_selection_candidate.json")


if __name__ == "__main__":
    main()
