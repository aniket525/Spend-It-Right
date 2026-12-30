import json
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"

with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

RANDOM_SEED = int(config["random_seed"])
unseen_cids = set(pd.read_csv(BASE_DIR / config["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())

tuning_start = pd.Timestamp(config["date_splits_utc"]["tuning_start_inclusive"])
final_test_start = pd.Timestamp(config["date_splits_utc"]["final_test_start_inclusive"])
final_test_end = pd.Timestamp(config["date_splits_utc"]["final_test_end_exclusive"])

videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
videos["views_num"] = pd.to_numeric(videos["views"], errors="coerce")
videos["likes_num"] = pd.to_numeric(videos["likes"], errors="coerce")
videos["comments_num"] = pd.to_numeric(videos["comments"], errors="coerce")
videos["publication_hour"] = videos["published_dt"].dt.hour.astype("Int64")

def assign_split(dt):
    if dt >= final_test_end:
        return "post_cutoff_30d_buffer"
    if dt >= final_test_start:
        return "final_test"
    if dt >= tuning_start:
        return "tuning"
    return "training"

videos["date_split"] = videos["published_dt"].apply(assign_split)
videos["creator_split"] = np.where(
    videos["channel_id"].astype(str).str.strip().isin(unseen_cids),
    "unseen_creator",
    "training_creator",
)

def compute_hist_features(hist_df, pred_dt):
    """Compute permitted historical features strictly from eligible earlier posts."""
    v = hist_df["views_num"].values
    l = hist_df["likes_num"].values
    c = hist_df["comments_num"].values
    med_v = float(np.median(v))
    mean_v = float(np.mean(v))
    std_log_v = float(np.std(np.log1p(v))) if len(v) > 1 else 0.0

    latest_3_v = v[-3:] if len(v) >= 3 else v
    med_v_3 = float(np.median(latest_3_v))
    trend_3_vs_10 = float(np.log((med_v_3 + 1.0) / (med_v + 1.0)))

    valid_v = v > 0
    like_rates = np.where(valid_v, (l / np.where(valid_v, v, 1.0)) * 100.0, np.nan)
    med_like_rate = float(np.nanmedian(like_rates)) if np.any(~np.isnan(like_rates)) else np.nan

    valid_eng = valid_v & (~np.isnan(c))
    eng_rates = np.where(valid_eng, ((l + np.where(valid_eng, c, 0.0)) / np.where(valid_eng, v, 1.0)) * 100.0, np.nan)
    med_eng_rate = float(np.nanmedian(eng_rates)) if np.any(~np.isnan(eng_rates)) else np.nan

    days_since_prev = float((pred_dt - hist_df["published_dt"].iloc[-1]).total_seconds() / 86400.0)
    span_days = float((hist_df["published_dt"].iloc[-1] - hist_df["published_dt"].iloc[0]).total_seconds() / 86400.0)
    upload_freq_wk = float((len(hist_df) / max(span_days, 1.0)) * 7.0)

    return {
        "hist_log_median_views": float(np.log1p(med_v)),
        "hist_log_mean_views": float(np.log1p(mean_v)),
        "hist_log_std_views": std_log_v,
        "hist_trend_3_vs_10": trend_3_vs_10,
        "hist_median_like_rate": med_like_rate,
        "hist_median_engagement_rate": med_eng_rate,
        "hist_days_since_prev_post": days_since_prev,
        "hist_upload_freq_per_week": upload_freq_wk,
    }

records = []
llm_candidates = []

for cid, grp in videos.groupby("channel_id"):
    grp_s = grp.sort_values("published_dt").reset_index(drop=True)
    for idx, row in grp_s.iterrows():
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

        h10 = compute_hist_features(latest_10, pred_dt)
        latest_3 = eligible.iloc[-3:]
        h3 = compute_hist_features(latest_3, pred_dt)

        rec = {
            "video_id": row["video_id"],
            "channel_id": cid,
            "prediction_date": row["published_at"],
            "date_split": row["date_split"],
            "creator_split": row["creator_split"],
            "domain": row["domain"],
            "actual_views": int(actual_views),
            "usual_views": usual_views,
            "target": target,
            "eligible_previous_post_count": n_elig,
            "duration_seconds": row["duration_seconds"],
            "title_length": row["title_length"],
            "title_word_count": row["title_word_count"],
            "description_missing": int(bool(row["description_missing"])),
            "description_length": row["description_length"],
            "description_word_count": row["description_word_count"],
            "publication_month": row["publication_month"],
            "publication_weekday": row["publication_weekday"],
            "publication_hour": row["publication_hour"],
            **h10,
            "h3_hist_log_median_views": h3["hist_log_median_views"],
            "h3_hist_log_mean_views": h3["hist_log_mean_views"],
            "h3_hist_log_std_views": h3["hist_log_std_views"],
            "h3_hist_trend_3_vs_10": h3["hist_trend_3_vs_10"],
            "h3_hist_median_like_rate": h3["hist_median_like_rate"],
            "h3_hist_median_engagement_rate": h3["hist_median_engagement_rate"],
            "h3_hist_days_since_prev_post": h3["hist_days_since_prev_post"],
            "h3_hist_upload_freq_per_week": h3["hist_upload_freq_per_week"],
        }
        records.append(rec)

        if row["date_split"] == "final_test":
            caption = (str(row["title"]) + " | " + ("" if pd.isna(row["description"]) else str(row["description"])[:300])).strip()
            llm_candidates.append({
                "video_id": row["video_id"],
                "creator_split": row["creator_split"],
                "domain": row["domain"],
                "prediction_date": row["published_at"],
                "caption": caption,
                "earlier_10_views": json.dumps([int(x) for x in latest_10["views_num"].tolist()]),
                "usual_views": usual_views,
                "actual_views": int(actual_views),
                "actual_target": target,
            })

out_df = pd.DataFrame(records)
out_df.to_csv(PROC_DIR / "influencer_intel_training_dataset.csv", index=False)

# Build 200-post LLM baseline sample (100 training_creator + 100 unseen_creator from final_test)
llm_df = pd.DataFrame(llm_candidates)
train_llm = llm_df[llm_df["creator_split"] == "training_creator"].sample(n=100, random_state=RANDOM_SEED)
unseen_llm = llm_df[llm_df["creator_split"] == "unseen_creator"].sample(n=100, random_state=RANDOM_SEED)
llm_sample = pd.concat([train_llm, unseen_llm], ignore_index=True).sample(frac=1.0, random_state=RANDOM_SEED).reset_index(drop=True)
llm_sample.insert(0, "sample_id", range(1, len(llm_sample) + 1))
llm_sample.to_csv(PROC_DIR / "influencer_intel_llm_baseline_sample.csv", index=False)

print("Saved influencer_intel_training_dataset.csv:", len(out_df), "eligible posts")
print("Split breakdown:\n", out_df.groupby(["creator_split", "date_split"]).size().to_string())
print("Saved influencer_intel_llm_baseline_sample.csv:", len(llm_sample), "rows")
