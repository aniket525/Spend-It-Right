"""P2-D: Read-Only Data Coverage Assessment & Expansion Feasibility Audit.

Zero API calls. Zero dataset edits. Zero model retrains. Zero production code changes.
Uses training/tuning data ONLY for Influencer Intel learning curve (drops final_test immediately).
"""

import json
import math
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"
V2_DIR = BASE_DIR / "models" / "influencer_intel_v2"
V2_DATA_DIR = BASE_DIR / "data" / "influencer_intel_v2"
TS_MODEL_DIR = BASE_DIR / "models" / "trend_scout"
OUT_JSON = BASE_DIR / "reports" / "p2" / "p2d_data_coverage_results.json"

import sys
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix

FINAL_TEST_START = pd.Timestamp("2026-10-01T00:00:00Z")


def api_quota_estimate(n_creators: int, posts_per_creator: int, use_search_for_discovery: bool = False) -> dict:
    """Official YouTube Data API v3 unit costs (Google docs) applied to the Spend It Right workflow:
    - channels.list: 1 unit per call (up to 50 channel IDs per call)
    - playlistItems.list: 1 unit per call (up to 50 items per page)
    - videos.list: 1 unit per call (up to 50 video IDs per call)
    - search.list: 100 units per call (if discovering new creators by search)
    Default daily free quota: 10,000 units/day.
    """
    channel_calls = math.ceil(n_creators / 50.0)
    pages_per_creator = math.ceil(posts_per_creator / 50.0)
    playlist_calls = n_creators * pages_per_creator
    # Assume ~10% buffer for private/deleted/unavailable videos when collecting latest N
    videos_fetched_est = int(math.ceil(n_creators * posts_per_creator * 1.10))
    video_calls = math.ceil(videos_fetched_est / 50.0)
    discovery_calls = (n_creators * 100) if use_search_for_discovery else 0  # ~1 search query per new creator (estimate)
    total_units = channel_calls + playlist_calls + video_calls + discovery_calls
    days_at_10k = round(total_units / 10_000.0, 2)
    return {
        "n_creators": n_creators,
        "posts_per_creator": posts_per_creator,
        "target_videos": n_creators * posts_per_creator,
        "est_videos_fetched_with_10pct_buffer": videos_fetched_est,
        "official_channel_list_units": channel_calls,
        "official_playlist_items_units": playlist_calls,
        "official_videos_list_units": video_calls,
        "assumed_search_discovery_units": discovery_calls,
        "total_estimated_units": total_units,
        "days_at_10k_free_quota": days_at_10k,
    }


def main():
    creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")

    # 1. Dataset integrity & coverage audit
    span_days = (videos.groupby("channel_id")["published_dt"].max() - videos.groupby("channel_id")["published_dt"].min()).dt.total_seconds() / 86400.0
    posts_per_creator = videos.groupby("channel_id").size()

    day_thresholds = [30, 40, 60, 100, 180, 365, 540]
    post_thresholds = [10, 20, 30, 40, 60, 100, 200]
    creator_missing = creators.isna().sum().to_dict()
    video_cols = [c for c in ["views", "likes", "comments", "title_clean", "description_clean", "duration_seconds", "published_at"] if c in videos.columns]
    video_missing = {c: int(videos[c].isna().sum()) for c in video_cols}

    integrity = {
        "total_creators": int(len(creators)),
        "unique_creator_ids": int(creators["channel_id"].astype(str).str.strip().nunique()),
        "total_videos": int(len(videos)),
        "unique_video_ids": int(videos["video_id"].astype(str).str.strip().nunique()),
        "duplicate_video_ids": int(videos["video_id"].astype(str).str.strip().duplicated().sum()),
        "date_min_utc": str(videos["published_dt"].min()),
        "date_max_utc": str(videos["published_dt"].max()),
        "posts_per_creator": {k: int(v) for k, v in posts_per_creator.agg(["min", "median", "mean", "max"]).to_dict().items()},
        "creator_span_days": {
            "min": round(float(span_days.min()), 1),
            "p25": round(float(span_days.quantile(0.25)), 1),
            "median": round(float(span_days.median()), 1),
            "mean": round(float(span_days.mean()), 1),
            "p75": round(float(span_days.quantile(0.75)), 1),
            "p90": round(float(span_days.quantile(0.90)), 1),
            "max": round(float(span_days.max()), 1),
        },
        "creators_at_least_days": {str(d): int((span_days >= d).sum()) for d in day_thresholds},
        "creators_at_least_usable_posts": {str(p): int((posts_per_creator >= p).sum()) for p in post_thresholds},
        "missing_creator_metadata": {k: int(v) for k, v in creator_missing.items() if int(v) > 0},
        "missing_video_metadata": video_missing,
    }

    print("=== DATASET INTEGRITY & COVERAGE ===")
    print(json.dumps(integrity, indent=2))

    # 2. Influencer Intel learning curve (TUNING ONLY — drop final_test immediately!)
    learning_curve = {}
    v2_ds_path = V2_DATA_DIR / "dataset_v2.csv"
    if v2_ds_path.exists():
        ds = pd.read_csv(v2_ds_path)
        # STRICT: drop final_test immediately
        ds = ds[ds["date_split"] != "final_test"].copy()
        tune_ds = ds[ds["date_split"] == "tuning"].copy()

        model_v2 = joblib.load(V2_DIR / "influencer_intel_v2_model.joblib")
        pi_art = joblib.load(V2_DIR / "influencer_intel_v2_pi_artifacts.joblib")
        with open(V2_DIR / "model_config_v2.json", "r", encoding="utf-8") as f:
            mcfg = json.load(f)

        feat_cols = list(mcfg.get("numeric_features", [])) + list(mcfg.get("categorical_features", []))
        target_col = mcfg.get("target_col", "target")
        # Compute prior history count strictly within dataset_v2 column if present
        hist_col = next((c for c in ["eligible_prev_posts", "hist_post_count", "prior_post_count", "n_hist_posts"] if c in tune_ds.columns), None)
        preds = model_v2.predict(tune_ds[feat_cols])
        y_true = tune_ds[target_col].values.astype(float)
        # Use frozen PI half-width from artifact (if scalar or conformal dict)
        q80 = None
        if isinstance(pi_art, dict):
            for k in ["global_q80", "q80", "half_width", "residual_q80"]:
                if k in pi_art and isinstance(pi_art[k], (int, float)):
                    q80 = float(pi_art[k])
                    break
        if q80 is None:
            q80 = float(np.quantile(np.abs(y_true - preds), 0.80))

        tune_ds["_pred"] = preds
        tune_ds["_y"] = y_true
        tune_ds["_ae"] = np.abs(y_true - preds)
        tune_ds["_cov80"] = (tune_ds["_ae"] <= q80).astype(float)
        tune_ds["_width80"] = 2.0 * q80

        print(f"\n=== INFLUENCER INTEL FROZEN V2 LEARNING CURVE (TUNING ONLY | hist_col={hist_col} | n_rows={len(tune_ds)}) ===")
        for group_name, mask_g in [
            ("all_tuning", np.ones(len(tune_ds), dtype=bool)),
            ("trained_creators", (tune_ds["creator_split"] == "training_creator").values),
            ("unseen_creators", (tune_ds["creator_split"] == "unseen_creator").values),
        ]:
            learning_curve[group_name] = {}
            gdf = tune_ds[mask_g]
            if hist_col:
                for thr in [10, 20, 30, 40, 60, 100]:
                    sub = gdf[gdf[hist_col] >= thr]
                    if len(sub) == 0:
                        learning_curve[group_name][f">={thr}"] = {"rows": 0, "creators": 0, "note": "unavailable (40-post cap)"}
                    else:
                        rec = {
                            "rows": int(len(sub)),
                            "creators": int(sub["channel_id"].nunique()),
                            "mae": round(float(sub["_ae"].mean()), 4),
                            "cov80_pct": round(100.0 * float(sub["_cov80"].mean()), 2),
                            "mean_pi_width": round(float(sub["_width80"].mean()), 4),
                        }
                        learning_curve[group_name][f">={thr}"] = rec
                        print(f"  {group_name:18s} hist>={thr:3d} | creators={rec['creators']:3d} rows={rec['rows']:3d} | MAE={rec['mae']:.4f} | cov80={rec['cov80_pct']:.1f}% | width={rec['mean_pi_width']:.4f}")
            else:
                rec = {
                    "rows": int(len(gdf)),
                    "creators": int(gdf["channel_id"].nunique()),
                    "mae": round(float(gdf["_ae"].mean()), 4),
                    "cov80_pct": round(100.0 * float(gdf["_cov80"].mean()), 2),
                    "mean_pi_width": round(float(gdf["_width80"].mean()), 4),
                    "note": "dataset_v2 uses >=10 causal eligible posts; explicit count column absent",
                }
                learning_curve[group_name]["all_eligible"] = rec
                print(f"  {group_name:18s} all_elig | creators={rec['creators']:3d} rows={rec['rows']:3d} | MAE={rec['mae']:.4f} | cov80={rec['cov80_pct']:.1f}% | width={rec['mean_pi_width']:.4f}")

    # 3. Trend Scout bucket coverage analysis (pre-final_test only, ref=2026-09-03)
    v_dev = videos[videos["published_dt"] < FINAL_TEST_START].copy().reset_index(drop=True)
    topics_df = load_frozen_topics(TS_MODEL_DIR / "frozen_topics.csv")
    non_noise_df = topics_df[topics_df["topic_type"].isin(["domain", "keyword_group"])].reset_index(drop=True)
    topic_hits = build_topic_hit_matrix(v_dev, non_noise_df)
    ref_dt = pd.Timestamp("2026-09-03T00:00:00Z")
    pub = v_dev["published_dt"]
    ts_cov = []
    print("\n=== TREND SCOUT 12-BUCKET NON-NOISE TOPIC COVERAGE (BEFORE 2026-09-03) ===")
    for i in range(12):
        lo = ref_dt - pd.Timedelta(weeks=4 * (i + 1))
        hi = ref_dt - pd.Timedelta(weeks=4 * i)
        m = ((pub >= lo) & (pub < hi)).values
        posts_i = int(m.sum())
        act_i = int(v_dev.loc[m, "channel_id"].nunique())
        topics_ge1 = sum(1 for tid in non_noise_df["topic_id"] if int((topic_hits[tid].values & m).sum()) >= 1)
        topics_ge5 = sum(1 for tid in non_noise_df["topic_id"] if int((topic_hits[tid].values & m).sum()) >= 5)
        rec = {
            "bucket": f"w-{4 * (i + 1)}..w-{4 * i}",
            "posts": posts_i,
            "active_creators": act_i,
            "non_noise_topics_ge1": topics_ge1,
            "non_noise_topics_ge5": topics_ge5,
        }
        ts_cov.append(rec)
        print(f"  {rec['bucket']:12s} | posts={posts_i:3d} | active={act_i:3d} | topics>=1={topics_ge1:2d}/50 | topics>=5={topics_ge5:2d}/50")

    # 4. YouTube Data API quota scenarios (no API calls made!)
    scenarios = {
        "A_existing_300x40": api_quota_estimate(300, 40, use_search_for_discovery=False),
        "B1_expanded_history_300x100": api_quota_estimate(300, 100, use_search_for_discovery=False),
        "B2_expanded_history_300x200": api_quota_estimate(300, 200, use_search_for_discovery=False),
        "C1_expanded_creators_500x100": api_quota_estimate(500, 100, use_search_for_discovery=True),
        "C2_expanded_creators_1000x100": api_quota_estimate(1000, 100, use_search_for_discovery=True),
    }
    print("\n=== YOUTUBE DATA API QUOTA ESTIMATES (OFFICIAL UNIT COSTS, 10,000 FREE UNITS/DAY) ===")
    for k, s in scenarios.items():
        print(f"  {k:<32s} videos={s['target_videos']:>7,} | units={s['total_estimated_units']:>7,} | days@10k={s['days_at_10k_free_quota']:5.2f}")

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "assessment_type": "read_only",
            "final_test_used_for_selection": False,
            "dataset_integrity": integrity,
            "influencer_intel_learning_curve_tuning": learning_curve,
            "trend_scout_bucket_coverage_2026_09_03": ts_cov,
            "youtube_api_quota_scenarios": scenarios,
        }, f, indent=2)
    print(f"\nSaved: {OUT_JSON}")


if __name__ == "__main__":
    main()
