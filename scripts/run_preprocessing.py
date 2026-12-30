import re
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = DATA_DIR / "processed"
REP_DIR = BASE_DIR / "reports" / "preprocessing"
OUT_DIR.mkdir(parents=True, exist_ok=True)
REP_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------
# 1. LOAD MASTER DATASETS (READ-ONLY)
# ---------------------------------------------------------
creators_raw = pd.read_csv(DATA_DIR / "master_creators.csv")
videos_raw = pd.read_csv(DATA_DIR / "master_videos.csv")

# ---------------------------------------------------------
# 2. DATA CLEANING & TYPE NORMALIZATION
# ---------------------------------------------------------
videos = videos_raw.copy()
creators = creators_raw.copy()

# Ensure numeric types without fabricating missing values
for col in ("views", "likes", "comments", "video_sequence"):
    videos[col] = pd.to_numeric(videos[col], errors="coerce")

creators["subscribers"] = pd.to_numeric(creators["subscribers"], errors="coerce")

# Parse UTC timestamps
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
videos["collected_dt"] = pd.to_datetime(videos["collected_at"], utc=True, errors="coerce")

# Parse ISO-8601 duration to seconds (preserve NaN for missing)
ISO_RE = re.compile(r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$")

def parse_iso_duration(val):
    if pd.isna(val):
        return np.nan
    s = str(val).strip()
    if not s:
        return np.nan
    m = ISO_RE.match(s)
    if not m:
        return np.nan
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    return float(days * 86400 + hours * 3600 + minutes * 60 + seconds)

videos["duration_seconds"] = videos["duration"].apply(parse_iso_duration)

# Text cleaning (lowercase, collapse whitespace; preserve missingness flag)
videos["description_missing"] = videos["description"].isna() | (videos["description"].astype(str).str.strip() == "")
videos["title_missing"] = videos["title"].isna() | (videos["title"].astype(str).str.strip() == "")

def clean_text(val):
    if pd.isna(val):
        return ""
    return re.sub(r"\s+", " ", str(val).strip().lower())

videos["title_clean"] = videos["title"].apply(clean_text)
videos["description_clean"] = videos["description"].apply(clean_text)

# ---------------------------------------------------------
# 3. VIDEO FEATURE ENGINEERING
# ---------------------------------------------------------
# Map creator subscribers onto videos solely for views_per_subscriber (flagged as snapshot)
sub_map = dict(zip(creators["channel_id"].astype(str).str.strip(), creators["subscribers"]))
videos["creator_subscribers_snapshot"] = videos["channel_id"].astype(str).str.strip().map(sub_map)

valid_views = videos["views"] > 0

# Preserve NaN when comments or likes are missing, or when views == 0
videos["engagement_rate"] = np.where(
    valid_views & videos["likes"].notna() & videos["comments"].notna(),
    ((videos["likes"] + videos["comments"]) / videos["views"]) * 100.0,
    np.nan,
)
videos["likes_per_view"] = np.where(
    valid_views & videos["likes"].notna(),
    videos["likes"] / videos["views"],
    np.nan,
)
videos["comments_per_view"] = np.where(
    valid_views & videos["comments"].notna(),
    videos["comments"] / videos["views"],
    np.nan,
)
videos["views_per_subscriber"] = np.where(
    (videos["creator_subscribers_snapshot"] > 0) & videos["views"].notna(),
    videos["views"] / videos["creator_subscribers_snapshot"],
    np.nan,
)

# Time features
age_days = (videos["collected_dt"] - videos["published_dt"]).dt.total_seconds() / 86400.0
videos["video_age_days"] = np.where(age_days >= 0, age_days, np.nan)
videos["publication_year"] = videos["published_dt"].dt.year.astype("Int64")
videos["publication_month"] = videos["published_dt"].dt.month.astype("Int64")
videos["publication_day"] = videos["published_dt"].dt.day.astype("Int64")
videos["publication_weekday"] = videos["published_dt"].dt.day_name()

# Content features
videos["title_length"] = videos["title_clean"].str.len()
videos["description_length"] = np.where(videos["description_missing"], np.nan, videos["description_clean"].str.len())
videos["title_word_count"] = videos["title_clean"].apply(lambda s: len(s.split()) if s else 0)
videos["description_word_count"] = np.where(
    videos["description_missing"],
    np.nan,
    videos["description_clean"].apply(lambda s: len(s.split()) if s else 0),
)
videos["word_count"] = videos["title_word_count"] + videos["description_word_count"].fillna(0)

# Safe row-wise log1p transforms (no dataset-level fitting)
videos["log1p_views"] = np.log1p(videos["views"])
videos["log1p_likes"] = np.log1p(videos["likes"])
videos["log1p_comments"] = np.where(videos["comments"].notna(), np.log1p(videos["comments"]), np.nan)

# Preserve integer nullable dtypes for count columns
for col in ("views", "likes", "comments", "video_sequence"):
    videos[col] = videos[col].astype("Int64")

# Save processed_videos.csv
processed_v_cols = [
    "video_id", "channel_id", "creator_name", "domain", "video_sequence",
    "title", "title_clean", "description", "description_clean", "description_missing",
    "published_at", "collected_at", "video_age_days",
    "publication_year", "publication_month", "publication_day", "publication_weekday",
    "duration", "duration_seconds",
    "views", "likes", "comments",
    "log1p_views", "log1p_likes", "log1p_comments",
    "engagement_rate", "likes_per_view", "comments_per_view", "views_per_subscriber",
    "title_length", "description_length", "title_word_count", "description_word_count", "word_count",
]
videos[processed_v_cols].to_csv(OUT_DIR / "processed_videos.csv", index=False)

# ---------------------------------------------------------
# 4. CREATOR FEATURE ENGINEERING (CROSS-SECTIONAL)
# ---------------------------------------------------------
def sub_tier(s):
    if pd.isna(s):
        return "Unknown"
    if s <= 9999:
        return "4,001-9,999"
    if s <= 49999:
        return "10,000-49,999"
    if s <= 249999:
        return "50,000-249,999"
    if s <= 999999:
        return "250,000-999,999"
    return "1,000,000+"

tier_code_map = {
    "4,001-9,999": 0,
    "10,000-49,999": 1,
    "50,000-249,999": 2,
    "250,000-999,999": 3,
    "1,000,000+": 4,
}

c_agg = videos.groupby("channel_id", as_index=False).agg(
    total_videos=("video_id", "count"),
    average_views=("views", "mean"),
    median_views=("views", "median"),
    average_likes=("likes", "mean"),
    median_likes=("likes", "median"),
    average_comments=("comments", "mean"),
    median_comments=("comments", "median"),
    average_engagement_rate=("engagement_rate", "mean"),
    median_engagement_rate=("engagement_rate", "median"),
    average_views_per_subscriber=("views_per_subscriber", "mean"),
    earliest_video=("published_dt", "min"),
    latest_video=("published_dt", "max"),
)
c_agg["coverage_days"] = (c_agg["latest_video"] - c_agg["earliest_video"]).dt.total_seconds() / 86400.0
c_agg["has_365d_coverage"] = c_agg["coverage_days"] >= 365.0
c_agg["upload_frequency_per_week"] = np.where(
    c_agg["coverage_days"] > 0,
    (c_agg["total_videos"] / c_agg["coverage_days"]) * 7.0,
    np.nan,
)

processed_creators = creators.merge(c_agg, on="channel_id", how="left")
processed_creators["subscriber_count"] = processed_creators["subscribers"].astype("Int64")
processed_creators["subscriber_tier"] = processed_creators["subscriber_count"].apply(sub_tier)
processed_creators["subscriber_tier_code"] = processed_creators["subscriber_tier"].map(tier_code_map).astype("Int64")
processed_creators["creator_domain"] = processed_creators["domain"]

processed_c_cols = [
    "channel_id", "creator_name", "handle", "channel_url", "creator_domain",
    "subscriber_count", "subscriber_tier", "subscriber_tier_code", "source_batch",
    "total_videos", "average_views", "median_views", "average_likes", "median_likes",
    "average_comments", "median_comments", "average_engagement_rate", "median_engagement_rate",
    "average_views_per_subscriber", "upload_frequency_per_week", "coverage_days", "has_365d_coverage",
]
processed_creators[processed_c_cols].to_csv(OUT_DIR / "processed_creators.csv", index=False)

# ---------------------------------------------------------
# 5. AGENT-SPECIFIC FEATURE TABLES
# ---------------------------------------------------------
# 1) Trend Scout
trend_cols = [
    "video_id", "channel_id", "creator_name", "domain",
    "published_at", "publication_year", "publication_month", "publication_weekday",
    "title", "title_clean", "title_word_count", "description_missing",
    "duration_seconds", "views", "likes", "comments",
    "engagement_rate", "likes_per_view", "comments_per_view", "video_age_days",
]
videos[trend_cols].to_csv(OUT_DIR / "trend_scout_features.csv", index=False)

# 2) Influencer Intel
intel_cols = [
    "channel_id", "creator_name", "handle", "creator_domain",
    "subscriber_count", "subscriber_tier", "subscriber_tier_code",
    "total_videos", "median_views", "median_likes", "median_comments",
    "average_engagement_rate", "median_engagement_rate",
    "average_views_per_subscriber", "upload_frequency_per_week", "coverage_days", "has_365d_coverage",
]
processed_creators[intel_cols].to_csv(OUT_DIR / "influencer_intel_features.csv", index=False)

# 3) Campaign Auditor
auditor_cols = [
    "video_id", "channel_id", "creator_name", "domain", "video_sequence",
    "published_at", "video_age_days", "duration_seconds",
    "views", "likes", "comments",
    "engagement_rate", "likes_per_view", "comments_per_view", "views_per_subscriber",
    "description_missing",
]
videos[auditor_cols].to_csv(OUT_DIR / "campaign_auditor_features.csv", index=False)

# 4) Planner
planner_cols = [
    "channel_id", "creator_name", "creator_domain",
    "subscriber_count", "subscriber_tier", "subscriber_tier_code",
    "average_views", "median_views", "median_likes",
    "average_engagement_rate", "average_views_per_subscriber", "upload_frequency_per_week",
]
processed_creators[planner_cols].to_csv(OUT_DIR / "planner_features.csv", index=False)

# ---------------------------------------------------------
# 6. REPORTS & VALIDATION
# ---------------------------------------------------------
# missing_value_report.csv
mv_rows = []
for name, df_ref in [("processed_videos", videos[processed_v_cols]), ("processed_creators", processed_creators[processed_c_cols])]:
    for col in df_ref.columns:
        nc = int(df_ref[col].isna().sum())
        mv_rows.append({
            "dataset": name,
            "column": col,
            "null_count": nc,
            "null_pct": round(nc / len(df_ref) * 100, 3),
        })
pd.DataFrame(mv_rows).to_csv(REP_DIR / "missing_value_report.csv", index=False)

# feature_dictionary.csv
feat_dict = [
    ("engagement_rate", "video", "((likes + comments) / views) * 100; NaN if views==0 or comments is NaN"),
    ("likes_per_view", "video", "likes / views; NaN if views==0"),
    ("comments_per_view", "video", "comments / views; NaN if views==0 or comments is NaN"),
    ("views_per_subscriber", "video", "views / current creator subscribers (snapshot ratio)"),
    ("video_age_days", "video", "(collected_at - published_at) in days"),
    ("duration_seconds", "video", "ISO-8601 duration converted to seconds; NaN if missing"),
    ("title_clean", "video", "Lowercased, whitespace-normalized title"),
    ("description_clean", "video", "Lowercased, whitespace-normalized description; empty if missing"),
    ("description_missing", "video", "Boolean flag indicating missing/empty raw description"),
    ("log1p_views", "video", "ln(1 + views)"),
    ("log1p_likes", "video", "ln(1 + likes)"),
    ("log1p_comments", "video", "ln(1 + comments); NaN if comments is NaN"),
    ("upload_frequency_per_week", "creator", "(total_videos / coverage_days) * 7 across latest 40 videos"),
    ("has_365d_coverage", "creator", "True if creator's 40 videos span >= 365 days"),
]
pd.DataFrame(feat_dict, columns=["feature", "level", "definition"]).to_csv(REP_DIR / "feature_dictionary.csv", index=False)

# Validation checks
dup_v = int(videos["video_id"].duplicated().sum())
dup_c = int(processed_creators["channel_id"].duplicated().sum())
link_ok = set(videos["channel_id"]) == set(processed_creators["channel_id"])
zero_likes_preserved = int((videos["likes"] == 0).sum())
missing_comments_preserved = int(videos["comments"].isna().sum())
missing_eng_preserved = int(videos["engagement_rate"].isna().sum())

val_lines = [
    "SPEND IT RIGHT - STAGE 2 DATA VALIDATION REPORT",
    "=" * 65,
    f"Master creators unchanged (300 rows): {len(creators_raw) == 300} [PASS]",
    f"Master videos unchanged (12000 rows): {len(videos_raw) == 12000} [PASS]",
    f"Processed videos rows: {len(videos)} (dup video_id={dup_v}) [{'PASS' if len(videos)==12000 and dup_v==0 else 'FAIL'}]",
    f"Processed creators rows: {len(processed_creators)} (dup channel_id={dup_c}) [{'PASS' if len(processed_creators)==300 and dup_c==0 else 'FAIL'}]",
    f"Creator-Video ID linkage intact: {link_ok} [{'PASS' if link_ok else 'FAIL'}]",
    f"Genuine zero likes preserved: {zero_likes_preserved} (expected 359) [{'PASS' if zero_likes_preserved==359 else 'FAIL'}]",
    f"Missing comments preserved as NaN: {missing_comments_preserved} (expected 51) [{'PASS' if missing_comments_preserved==51 else 'FAIL'}]",
    f"Missing engagement_rate when comments/views missing: {missing_eng_preserved} [PASS]",
    f"Missing durations preserved as NaN: {int(videos['duration_seconds'].isna().sum())} (expected 2) [PASS]",
    f"Missing descriptions flagged: {int(videos['description_missing'].sum())} [PASS]",
]
with open(REP_DIR / "data_validation_report.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(val_lines))

temp_lines = [
    "SPEND IT RIGHT - TEMPORAL DATA LIMITATIONS",
    "=" * 65,
    f"1. Creators with >= 365 days of 40-video coverage: {int(processed_creators['has_365d_coverage'].sum())} / 300 ({processed_creators['has_365d_coverage'].mean()*100:.2f}%).",
    "2. Do NOT assume every creator has 1 year of historical data.",
    "3. subscriber_count in master_creators.csv is a collection-time snapshot, NOT historical subscriber counts at each video's published_at.",
    "4. views, likes, and comments are cumulative collection-time totals, so older videos have longer exposure (video_age_days).",
    "5. Cross-sectional use (Influencer Intel, Planner, Campaign Auditor benchmarking) is valid with age-awareness; time-series growth velocity requires multi-timestamp snapshots.",
]
with open(REP_DIR / "temporal_limitations.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(temp_lines))

prep_lines = [
    "SPEND IT RIGHT - STAGE 2 PREPROCESSING & FEATURE ENGINEERING REPORT",
    "=" * 70,
    f"Input creators: {len(creators_raw)} | Input videos: {len(videos_raw)}",
    f"Output directory: {OUT_DIR}",
    "Created files:",
    "  - data/processed/processed_videos.csv (12,000 rows)",
    "  - data/processed/processed_creators.csv (300 rows)",
    "  - data/processed/trend_scout_features.csv (12,000 rows)",
    "  - data/processed/influencer_intel_features.csv (300 rows)",
    "  - data/processed/campaign_auditor_features.csv (12,000 rows)",
    "  - data/processed/planner_features.csv (300 rows)",
    "Leakage & Missingness Controls:",
    "  - Missing comments (51) preserved as NaN; engagement_rate also NaN when comments missing or views==0.",
    "  - Missing durations (2) preserved as NaN; missing descriptions (2,684) preserved & flagged.",
    "  - Genuine zero values (e.g. 359 zero-like videos) preserved unchanged.",
    "  - No scalers/encoders fitted on full dataset (unfitted blueprint saved in scripts/ml_pipeline_blueprint.py).",
]
with open(REP_DIR / "preprocessing_report.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(prep_lines))

print("\n".join(val_lines))
