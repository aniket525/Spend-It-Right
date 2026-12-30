"""Build Influencer Intel v2 dataset with strictly causal features.

Strictly read-only with respect to all v1 datasets, splits, models, and reports.
Outputs only to data/processed/influencer_intel_v2/dataset_v2.csv.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"
OUT_DIR = PROC_DIR / "influencer_intel_v2"
OUT_DIR.mkdir(parents=True, exist_ok=True)

FORBIDDEN_MODEL_FEATURES = frozenset({
    "subscribers", "subscriber_count", "views", "actual_views", "likes",
    "comments", "target", "usual_views", "views_per_subscriber",
    "log1p_views", "log1p_likes", "log1p_comments", "engagement_rate",
    "likes_per_view", "comments_per_view", "video_age_days", "collected_at",
})

HASHTAG_RE = re.compile(r"#\w+")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
SHORTS_TAG_RE = re.compile(r"#shorts\b|\bshorts\b", re.IGNORECASE)
NON_ASCII_RE = re.compile(r"[^\x00-\x7F]")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def assign_split(dt: pd.Timestamp, tuning_start: pd.Timestamp, ft_start: pd.Timestamp, ft_end: pd.Timestamp) -> str:
    if dt >= ft_end:
        return "post_cutoff_30d_buffer"
    if dt >= ft_start:
        return "final_test"
    if dt >= tuning_start:
        return "tuning"
    return "training"


def validate_no_future_rows(hist_df: pd.DataFrame, pred_dt: pd.Timestamp, lag_days: int = 7) -> None:
    if len(hist_df) == 0:
        return
    cutoff = pred_dt - pd.Timedelta(days=lag_days)
    if (hist_df["published_dt"] > cutoff).any():
        raise ValueError(f"Temporal leakage detected: historical post after cutoff {cutoff}")


def compute_text_features(title: str, desc: str) -> dict[str, float]:
    t = "" if pd.isna(title) else str(title)
    d = "" if pd.isna(desc) else str(desc)
    t_alpha = [ch for ch in t if ch.isalpha()]
    caps_ratio = (sum(1 for ch in t_alpha if ch.isupper()) / len(t_alpha)) if t_alpha else 0.0
    words = t.split()
    has_num = 1.0 if any(ch.isdigit() for ch in t) else 0.0
    return {
        "title_length": float(len(t)),
        "title_word_count": float(len(words)),
        "description_missing": 1.0 if (pd.isna(desc) or len(d.strip()) == 0) else 0.0,
        "description_length": float(len(d)),
        "description_word_count": float(len(d.split())),
        "title_has_question": 1.0 if "?" in t else 0.0,
        "title_has_exclamation": 1.0 if "!" in t else 0.0,
        "title_has_number": has_num,
        "title_caps_ratio": float(caps_ratio),
        "title_hashtag_count": float(len(HASHTAG_RE.findall(t))),
        "title_has_shorts_tag": 1.0 if SHORTS_TAG_RE.search(t) else 0.0,
        "title_has_non_ascii": 1.0 if NON_ASCII_RE.search(t) else 0.0,
        "title_pipe_or_colon": 1.0 if ("|" in t or ":" in t) else 0.0,
        "desc_hashtag_count": float(len(HASHTAG_RE.findall(d))),
        "desc_link_count": float(len(URL_RE.findall(d))),
        "desc_has_shorts_tag": 1.0 if SHORTS_TAG_RE.search(d) else 0.0,
    }


def compute_hist_features(
    hist_df: pd.DataFrame,
    pred_dt: pd.Timestamp,
    cur_dur: float,
    cur_title_len: float,
    cur_desc_missing: float,
    cur_desc_len: float,
    cur_is_short60: float,
    cur_is_short180: float,
    n_elig_total: int,
    prefix: str = "",
) -> dict[str, float]:
    """Compute strictly causal features from eligible earlier posts."""
    validate_no_future_rows(hist_df, pred_dt, lag_days=7)

    v = hist_df["views_num"].values.astype(float)
    l = hist_df["likes_num"].values.astype(float)
    c = hist_df["comments_num"].values.astype(float)
    durs = hist_df["duration_sec_num"].values.astype(float)
    t_lens = hist_df["title_len_num"].values.astype(float)
    d_miss = hist_df["desc_miss_num"].values.astype(float)
    d_lens = hist_df["desc_len_num"].values.astype(float)

    n_h = len(v)
    med_v = float(np.median(v))
    mean_v = float(np.mean(v))
    log_v = np.log1p(np.maximum(v, 0.0))
    med_log_v = float(np.median(log_v))
    mean_log_v = float(np.mean(log_v))
    std_log_v = float(np.std(log_v)) if n_h > 1 else 0.0
    q25, q75 = np.quantile(log_v, [0.25, 0.75])
    iqr_log_v = float(q75 - q25)
    mad_log_v = float(np.median(np.abs(log_v - med_log_v)))

    # Scale-free historical distribution shape (replaces raw opposing log_median/log_mean)
    skew_mean_minus_med = float(mean_log_v - med_log_v)
    max_minus_med_log = float(np.max(log_v) - med_log_v)
    med_minus_min_log = float(med_log_v - np.min(log_v))

    # Ratios relative to this window's median
    rel_ratios = np.log((np.maximum(v, 0.0) + 1.0) / (med_v + 1.0))
    recent1_log_ratio = float(rel_ratios[-1])
    pct_above_1p5x = float(np.mean(v >= 1.5 * med_v)) if med_v > 0 else 0.0
    pct_below_0p5x = float(np.mean(v <= 0.5 * med_v)) if med_v > 0 else 0.0

    # Fix H3 degeneracy: only compute 3-vs-10 trend when window has > 3 posts!
    if n_h > 3:
        med_v_3 = float(np.median(v[-3:]))
        trend_3_vs_window = float(np.log((med_v_3 + 1.0) / (med_v + 1.0)))
        recent3_mean_ratio = float(np.mean(rel_ratios[-3:]))
    else:
        trend_3_vs_window = np.nan
        recent3_mean_ratio = np.nan

    # EWMA of relative log ratios (half-life = 3 posts, oldest -> newest)
    ages_idx = np.arange(n_h - 1, -1, -1, dtype=float)
    weights = np.power(0.5, ages_idx / 3.0)
    weights /= weights.sum()
    ewma_log_ratio = float(np.sum(weights * rel_ratios))

    # Linear trend slope across post order (normalized to -1..1 index)
    if n_h >= 3:
        x = np.linspace(-1.0, 1.0, n_h)
        slope_log_ratio = float(np.polyfit(x, rel_ratios, 1)[0])
    else:
        slope_log_ratio = np.nan

    # Engagement rates strictly from historical posts
    valid_v = v > 0
    like_rates = np.where(valid_v, (l / np.where(valid_v, v, 1.0)) * 100.0, np.nan)
    med_like_rate = float(np.nanmedian(like_rates)) if np.any(~np.isnan(like_rates)) else np.nan
    recent_like_rate = float(like_rates[-1]) if not np.isnan(like_rates[-1]) else np.nan
    like_rate_recent_ratio = (
        float(np.log((max(recent_like_rate, 0.0) + 0.1) / (max(med_like_rate, 0.0) + 0.1)))
        if (not np.isnan(recent_like_rate) and not np.isnan(med_like_rate))
        else np.nan
    )

    valid_eng = valid_v & (~np.isnan(c))
    eng_rates = np.where(valid_eng, ((l + np.where(valid_eng, c, 0.0)) / np.where(valid_eng, v, 1.0)) * 100.0, np.nan)
    med_eng_rate = float(np.nanmedian(eng_rates)) if np.any(~np.isnan(eng_rates)) else np.nan

    # Cadence features
    days_since_prev = float((pred_dt - hist_df["published_dt"].iloc[-1]).total_seconds() / 86400.0)
    span_days = float((hist_df["published_dt"].iloc[-1] - hist_df["published_dt"].iloc[0]).total_seconds() / 86400.0)
    upload_freq_wk = float((n_h / max(span_days, 1.0)) * 7.0)
    log_days_since_prev = float(np.log1p(max(days_since_prev, 0.0)))
    log_upload_freq_wk = float(np.log1p(max(upload_freq_wk, 0.0)))
    # Cadence ratio: is this gap unusually long/short vs creator's median inter-post gap?
    if n_h >= 2:
        gaps = np.diff(hist_df["published_dt"].astype("int64").values) / 86400e9
        med_gap = float(np.median(gaps))
        gap_ratio_vs_hist = float(np.log((max(days_since_prev, 0.0) + 0.5) / (max(med_gap, 0.0) + 0.5)))
    else:
        gap_ratio_vs_hist = np.nan

    # Causal format / duration alignment features (HUGE for Shorts vs long-form!)
    valid_durs = durs[~np.isnan(durs)]
    if len(valid_durs) > 0:
        hist_med_dur = float(np.median(valid_durs))
        hist_frac_short60 = float(np.mean(valid_durs <= 60.0))
        hist_frac_short180 = float(np.mean(valid_durs <= 180.0))
        hist_std_log_dur = float(np.std(np.log1p(np.maximum(valid_durs, 0.0)))) if len(valid_durs) > 1 else 0.0
    else:
        hist_med_dur = np.nan
        hist_frac_short60 = np.nan
        hist_frac_short180 = np.nan
        hist_std_log_dur = np.nan

    if not np.isnan(cur_dur) and not np.isnan(hist_med_dur):
        log_dur_ratio_vs_hist = float(np.log((max(cur_dur, 0.0) + 1.0) / (max(hist_med_dur, 0.0) + 1.0)))
        abs_log_dur_ratio = abs(log_dur_ratio_vs_hist)
    else:
        log_dur_ratio_vs_hist = np.nan
        abs_log_dur_ratio = np.nan

    # Same-format historical relative performance (60s Shorts vs >60s long-form)
    if not np.isnan(cur_is_short60) and len(valid_durs) > 0:
        same_mask = (~np.isnan(durs)) & ((durs <= 60.0) == (cur_is_short60 > 0.5))
        other_mask = (~np.isnan(durs)) & ((durs <= 60.0) != (cur_is_short60 > 0.5))
        same_cnt = int(same_mask.sum())
        if same_cnt > 0:
            same_fmt_med_ratio = float(np.median(rel_ratios[same_mask]))
            same_fmt_frac = float(same_cnt / n_h)
            # Shrunk toward 0.0 (Bayesian shrinkage with prior strength 2)
            same_fmt_shrunk_ratio = float((np.sum(rel_ratios[same_mask])) / (same_cnt + 2.0))
        else:
            same_fmt_med_ratio = np.nan
            same_fmt_frac = 0.0
            same_fmt_shrunk_ratio = 0.0
        if other_mask.sum() > 0 and same_cnt > 0:
            fmt_gap_same_minus_other = float(np.median(rel_ratios[same_mask]) - np.median(rel_ratios[other_mask]))
        else:
            fmt_gap_same_minus_other = 0.0
        fmt_switch_to_short60 = 1.0 if (cur_is_short60 > 0.5 and hist_frac_short60 < 0.3) else 0.0
        fmt_switch_to_long60 = 1.0 if (cur_is_short60 < 0.5 and hist_frac_short60 > 0.7) else 0.0
    else:
        same_fmt_med_ratio = np.nan
        same_fmt_frac = np.nan
        same_fmt_shrunk_ratio = 0.0
        fmt_gap_same_minus_other = 0.0
        fmt_switch_to_short60 = 0.0
        fmt_switch_to_long60 = 0.0

    # Same-format historical relative performance (180s Shorts vs >180s long-form)
    if not np.isnan(cur_is_short180) and len(valid_durs) > 0:
        same180 = (~np.isnan(durs)) & ((durs <= 180.0) == (cur_is_short180 > 0.5))
        s180_cnt = int(same180.sum())
        same_fmt180_shrunk_ratio = float(np.sum(rel_ratios[same180]) / (s180_cnt + 2.0)) if s180_cnt > 0 else 0.0
    else:
        same_fmt180_shrunk_ratio = 0.0

    # Relative text features vs creator's own history
    rel_title_len = float(cur_title_len - float(np.median(t_lens)))
    rel_desc_miss = float(cur_desc_missing - float(np.mean(d_miss)))
    med_d_len = float(np.median(d_lens))
    log_desc_len_ratio = float(np.log((cur_desc_len + 1.0) / (med_d_len + 1.0)))

    feats = {
        # Legacy v1 reference features (kept for controlled ablation only)
        "hist_log_median_views": med_log_v,
        "hist_log_mean_views": mean_log_v,
        "hist_log_std_views": std_log_v,
        "hist_trend_3_vs_10": trend_3_vs_window,
        "hist_median_like_rate": med_like_rate,
        "hist_median_engagement_rate": med_eng_rate,
        "hist_days_since_prev_post": days_since_prev,
        "hist_upload_freq_per_week": upload_freq_wk,
        # New v2 scale-free historical features
        "hist_iqr_log_views": iqr_log_v,
        "hist_mad_log_views": mad_log_v,
        "hist_skew_mean_minus_med": skew_mean_minus_med,
        "hist_max_minus_med_log": max_minus_med_log,
        "hist_med_minus_min_log": med_minus_min_log,
        "hist_recent1_log_ratio": recent1_log_ratio,
        "hist_recent3_mean_ratio": recent3_mean_ratio,
        "hist_ewma_log_ratio": ewma_log_ratio,
        "hist_slope_log_ratio": slope_log_ratio,
        "hist_pct_above_1p5x": pct_above_1p5x,
        "hist_pct_below_0p5x": pct_below_0p5x,
        "hist_like_rate_recent_ratio": like_rate_recent_ratio,
        "hist_log_days_since_prev": log_days_since_prev,
        "hist_log_upload_freq_wk": log_upload_freq_wk,
        "hist_gap_ratio_vs_hist": gap_ratio_vs_hist,
        "hist_n_elig_log": float(np.log1p(n_elig_total)),
        # New v2 causal format/duration alignment features
        "hist_frac_short60": hist_frac_short60,
        "hist_frac_short180": hist_frac_short180,
        "hist_std_log_dur": hist_std_log_dur,
        "hist_log_dur_ratio": log_dur_ratio_vs_hist,
        "hist_abs_log_dur_ratio": abs_log_dur_ratio,
        "hist_same_fmt60_med_ratio": same_fmt_med_ratio,
        "hist_same_fmt60_frac": same_fmt_frac,
        "hist_same_fmt60_shrunk_ratio": same_fmt_shrunk_ratio,
        "hist_fmt_gap_same_minus_other": fmt_gap_same_minus_other,
        "hist_fmt_switch_to_short60": fmt_switch_to_short60,
        "hist_fmt_switch_to_long60": fmt_switch_to_long60,
        "hist_same_fmt180_shrunk_ratio": same_fmt180_shrunk_ratio,
        # Relative text features
        "rel_title_len": rel_title_len,
        "rel_desc_miss": rel_desc_miss,
        "log_desc_len_ratio": log_desc_len_ratio,
    }
    if prefix:
        return {f"{prefix}{k}": val for k, val in feats.items()}
    return feats


def build_dataset() -> tuple[pd.DataFrame, dict]:
    cfg_path = COMP_DIR / "reproducibility_config.json"
    unseen_path = COMP_DIR / "unseen_creators.csv"
    vid_path = PROC_DIR / "processed_videos.csv"

    with open(cfg_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    unseen_cids = set(pd.read_csv(unseen_path)["channel_id"].astype(str).str.strip())
    tuning_start = pd.Timestamp(config["date_splits_utc"]["tuning_start_inclusive"])
    ft_start = pd.Timestamp(config["date_splits_utc"]["final_test_start_inclusive"])
    ft_end = pd.Timestamp(config["date_splits_utc"]["final_test_end_exclusive"])

    videos = pd.read_csv(vid_path)
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    videos["views_num"] = pd.to_numeric(videos["views"], errors="coerce")
    videos["likes_num"] = pd.to_numeric(videos["likes"], errors="coerce")
    videos["comments_num"] = pd.to_numeric(videos["comments"], errors="coerce")
    videos["duration_sec_num"] = pd.to_numeric(videos["duration_seconds"], errors="coerce")
    videos["title_len_num"] = videos["title"].fillna("").astype(str).str.len().astype(float)
    videos["desc_len_num"] = videos["description"].fillna("").astype(str).str.len().astype(float)
    videos["desc_miss_num"] = (videos["description"].isna() | (videos["description"].fillna("").astype(str).str.strip() == "")).astype(float)
    videos["publication_hour"] = videos["published_dt"].dt.hour.astype(float)
    videos["publication_dow_num"] = videos["published_dt"].dt.dayofweek.astype(float)
    videos["date_split"] = videos["published_dt"].apply(lambda d: assign_split(d, tuning_start, ft_start, ft_end))
    videos["creator_split"] = np.where(
        videos["channel_id"].astype(str).str.strip().isin(unseen_cids),
        "unseen_creator",
        "training_creator",
    )

    records = []
    for cid, grp in videos.groupby("channel_id"):
        grp_s = grp.sort_values("published_dt").reset_index(drop=True)
        for _, row in grp_s.iterrows():
            if row["date_split"] == "post_cutoff_30d_buffer":
                continue
            pred_dt = row["published_dt"]
            cutoff = pred_dt - pd.Timedelta(days=7)
            eligible = grp_s[grp_s["published_dt"] <= cutoff]
            n_elig = len(eligible)
            if n_elig < 10:
                continue

            latest_10 = eligible.iloc[-10:]
            usual_views = float(np.median(latest_10["views_num"].values))
            actual_views = float(row["views_num"])
            target = float(np.log((actual_views + 1.0) / (usual_views + 1.0)))

            cur_dur = float(row["duration_sec_num"]) if pd.notna(row["duration_sec_num"]) else np.nan
            cur_is_short60 = (1.0 if cur_dur <= 60.0 else 0.0) if not np.isnan(cur_dur) else np.nan
            cur_is_short180 = (1.0 if cur_dur <= 180.0 else 0.0) if not np.isnan(cur_dur) else np.nan
            cur_is_long600 = (1.0 if cur_dur >= 600.0 else 0.0) if not np.isnan(cur_dur) else np.nan

            tf = compute_text_features(row["title"], row["description"])
            h10 = compute_hist_features(
                latest_10, pred_dt, cur_dur,
                tf["title_length"], tf["description_missing"], tf["description_length"],
                cur_is_short60, cur_is_short180, n_elig, prefix="",
            )
            latest_3 = eligible.iloc[-3:]
            h3 = compute_hist_features(
                latest_3, pred_dt, cur_dur,
                tf["title_length"], tf["description_missing"], tf["description_length"],
                cur_is_short60, cur_is_short180, 3, prefix="h3_",
            )

            # Cyclical temporal features
            hour = float(row["publication_hour"])
            dow = float(row["publication_dow_num"])
            month = float(row["publication_month"])

            rec = {
                "video_id": row["video_id"],
                "channel_id": cid,
                "prediction_date": row["published_at"],
                "date_split": row["date_split"],
                "creator_split": row["creator_split"],
                "domain": row["domain"],
                "title_text": "" if pd.isna(row["title"]) else str(row["title"]),
                "actual_views": int(actual_views),
                "usual_views": usual_views,
                "target": target,
                "eligible_previous_post_count": n_elig,
                "duration_seconds": cur_dur,
                "log1p_duration_seconds": float(np.log1p(max(cur_dur, 0.0))) if not np.isnan(cur_dur) else np.nan,
                "is_short_le_60s": cur_is_short60,
                "is_short_le_180s": cur_is_short180,
                "is_long_ge_600s": cur_is_long600,
                "publication_month": month,
                "publication_weekday": row["publication_weekday"],
                "publication_hour": hour,
                "pub_hour_sin": float(np.sin(2 * np.pi * hour / 24.0)),
                "pub_hour_cos": float(np.cos(2 * np.pi * hour / 24.0)),
                "pub_dow_sin": float(np.sin(2 * np.pi * dow / 7.0)),
                "pub_dow_cos": float(np.cos(2 * np.pi * dow / 7.0)),
                "is_weekend": 1.0 if dow >= 5 else 0.0,
                "pub_month_sin": float(np.sin(2 * np.pi * month / 12.0)),
                "pub_month_cos": float(np.cos(2 * np.pi * month / 12.0)),
                **tf,
                **h10,
                **h3,
            }
            records.append(rec)

    out_df = pd.DataFrame(records)
    out_path = OUT_DIR / "dataset_v2.csv"
    out_df.to_csv(out_path, index=False)

    hashes = {
        "processed_videos_sha256": sha256_file(vid_path),
        "reproducibility_config_sha256": sha256_file(cfg_path),
        "unseen_creators_sha256": sha256_file(unseen_path),
        "dataset_v2_sha256": sha256_file(out_path),
        "total_rows": len(out_df),
        "split_counts": pd.crosstab(out_df["creator_split"], out_df["date_split"]).to_dict(),
        "h3_trend_all_nan_count": int(out_df["h3_hist_trend_3_vs_10"].isna().sum()),
        "h3_trend_non_nan_count": int(out_df["h3_hist_trend_3_vs_10"].notna().sum()),
    }
    with open(OUT_DIR / "dataset_v2_manifest.json", "w", encoding="utf-8") as f:
        json.dump(hashes, f, indent=2)

    return out_df, hashes


if __name__ == "__main__":
    df, manifest = build_dataset()
    print(f"Saved {OUT_DIR / 'dataset_v2.csv'} ({len(df)} rows, {df.shape[1]} cols)")
    print(json.dumps(manifest, indent=2))
