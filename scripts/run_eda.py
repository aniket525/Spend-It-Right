import os
import re
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE_DIR = Path(__file__).resolve().parent.parent
EDA_DIR = BASE_DIR / "reports" / "eda"
CHARTS_DIR = EDA_DIR / "charts"
EDA_DIR.mkdir(parents=True, exist_ok=True)
CHARTS_DIR.mkdir(parents=True, exist_ok=True)

creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
videos = pd.read_csv(BASE_DIR / "data" / "master_videos.csv")

# ---------------------------------------------------------
# 1. DATA STRUCTURE & CONNECTION
# ---------------------------------------------------------
c_rows, c_cols = creators.shape
v_rows, v_cols = videos.shape
c_in_v = set(creators["channel_id"]).issubset(set(videos["channel_id"]))
v_in_c = set(videos["channel_id"]).issubset(set(creators["channel_id"]))

# ---------------------------------------------------------
# 2. CREATOR ANALYSIS
# ---------------------------------------------------------
creators["subscribers_num"] = pd.to_numeric(creators["subscribers"], errors="coerce")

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

tier_order = ["4,001-9,999", "10,000-49,999", "50,000-249,999", "250,000-999,999", "1,000,000+"]
creators["subscriber_tier"] = creators["subscribers_num"].apply(sub_tier)

# ---------------------------------------------------------
# 3. VIDEO PERFORMANCE & 5. ENGAGEMENT ANALYSIS
# ---------------------------------------------------------
videos["views_num"] = pd.to_numeric(videos["views"], errors="coerce")
videos["likes_num"] = pd.to_numeric(videos["likes"], errors="coerce")
videos["comments_num"] = pd.to_numeric(videos["comments"], errors="coerce")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")

# Merge creator subscribers and tier onto videos
merged = videos.merge(
    creators[["channel_id", "subscribers_num", "subscriber_tier"]],
    on="channel_id",
    how="left",
)

# Safe engagement metrics (only when views > 0 and components are non-null)
valid_views = merged["views_num"] > 0
merged["engagement_rate_pct"] = np.where(
    valid_views & merged["likes_num"].notna() & merged["comments_num"].notna(),
    ((merged["likes_num"] + merged["comments_num"]) / merged["views_num"]) * 100.0,
    np.nan,
)
merged["likes_per_view"] = np.where(
    valid_views & merged["likes_num"].notna(),
    merged["likes_num"] / merged["views_num"],
    np.nan,
)
merged["comments_per_view"] = np.where(
    valid_views & merged["comments_num"].notna(),
    merged["comments_num"] / merged["views_num"],
    np.nan,
)
merged["views_per_subscriber"] = np.where(
    merged["subscribers_num"] > 0,
    merged["views_num"] / merged["subscribers_num"],
    np.nan,
)

# Save creator_analysis.csv (per-creator summary)
creator_stats = merged.groupby(["channel_id", "creator_name", "domain", "subscribers_num", "subscriber_tier"], as_index=False).agg(
    video_count=("video_id", "count"),
    mean_views=("views_num", "mean"),
    median_views=("views_num", "median"),
    mean_likes=("likes_num", "mean"),
    median_likes=("likes_num", "median"),
    mean_comments=("comments_num", "mean"),
    median_comments=("comments_num", "median"),
    mean_engagement_rate_pct=("engagement_rate_pct", "mean"),
    mean_views_per_sub=("views_per_subscriber", "mean"),
    earliest_video=("published_dt", "min"),
    latest_video=("published_dt", "max"),
)
creator_stats["coverage_days"] = (creator_stats["latest_video"] - creator_stats["earliest_video"]).dt.days
creator_stats.to_csv(EDA_DIR / "creator_analysis.csv", index=False)

# ---------------------------------------------------------
# 4. DOMAIN PERFORMANCE ANALYSIS
# ---------------------------------------------------------
domain_df = merged.groupby("domain", as_index=False).agg(
    creator_count=("channel_id", "nunique"),
    video_count=("video_id", "count"),
    avg_views=("views_num", "mean"),
    median_views=("views_num", "median"),
    avg_likes=("likes_num", "mean"),
    median_likes=("likes_num", "median"),
    avg_comments=("comments_num", "mean"),
    median_comments=("comments_num", "median"),
    avg_engagement_rate_pct=("engagement_rate_pct", "mean"),
    median_engagement_rate_pct=("engagement_rate_pct", "median"),
    avg_views_per_sub=("views_per_subscriber", "mean"),
).sort_values("median_views", ascending=False)
domain_df.to_csv(EDA_DIR / "domain_analysis.csv", index=False)

# Save video_performance_analysis.csv (summary metrics + outliers)
perf_rows = []
for col, label in [("views_num", "views"), ("likes_num", "likes"), ("comments_num", "comments"), ("engagement_rate_pct", "engagement_rate_pct"), ("views_per_subscriber", "views_per_subscriber")]:
    s = merged[col].dropna()
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    outlier_cnt = int((s > (q3 + 1.5 * iqr)).sum())
    perf_rows.append({
        "metric": label,
        "count_non_null": int(s.count()),
        "missing_count": int(merged[col].isna().sum()),
        "zero_count": int((s == 0).sum()),
        "mean": round(float(s.mean()), 4),
        "std": round(float(s.std()), 4),
        "min": round(float(s.min()), 4),
        "p25": round(float(q1), 4),
        "median": round(float(s.median()), 4),
        "p75": round(float(q3), 4),
        "p95": round(float(s.quantile(0.95)), 4),
        "max": round(float(s.max()), 4),
        "iqr_upper_outliers": outlier_cnt,
    })
pd.DataFrame(perf_rows).to_csv(EDA_DIR / "video_performance_analysis.csv", index=False)

# ---------------------------------------------------------
# 6. DATE AND TIME ANALYSIS
# ---------------------------------------------------------
earliest_pub = merged["published_dt"].min()
latest_pub = merged["published_dt"].max()
total_span_days = (latest_pub - earliest_pub).days

monthly = merged.assign(year_month=merged["published_dt"].dt.strftime("%Y-%m")).groupby("year_month", as_index=False).agg(
    video_count=("video_id", "count"),
    unique_creators=("channel_id", "nunique"),
    median_views=("views_num", "median"),
).sort_values("year_month")
monthly.to_csv(EDA_DIR / "monthly_video_distribution.csv", index=False)

creators_ge_365d = int((creator_stats["coverage_days"] >= 365).sum())

# ---------------------------------------------------------
# 7. DATA QUALITY REPORT
# ---------------------------------------------------------
iso_dur_re = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$|^P(\d+)DT")
dq_rows = []
for dataset_name, df_ref in [("master_creators", creators), ("master_videos", videos)]:
    for col in df_ref.columns:
        if col.endswith("_num") or col.endswith("_dt"):
            continue
        null_c = int(df_ref[col].isna().sum())
        empty_c = int((df_ref[col].astype(str).str.strip() == "").sum()) if df_ref[col].dtype == object else 0
        dq_rows.append({
            "dataset": dataset_name,
            "column": col,
            "dtype": str(df_ref[col].dtype),
            "null_count": null_c,
            "null_pct": round(null_c / len(df_ref) * 100, 3),
            "unique_values": int(df_ref[col].nunique(dropna=True)),
        })
pd.DataFrame(dq_rows).to_csv(EDA_DIR / "data_quality_report.csv", index=False)

# ---------------------------------------------------------
# CHARTS (6 clear plots)
# ---------------------------------------------------------
plt.style.use("seaborn-v0_8-whitegrid")

# Chart 1: Subscriber tier distribution
tier_counts = creators["subscriber_tier"].value_counts().reindex(tier_order, fill_value=0)
fig, ax = plt.subplots(figsize=(8, 4.5))
bars = ax.bar(tier_counts.index, tier_counts.values, color="#2563eb")
ax.set_title("Creator Distribution by Subscriber Tier (N=300)", fontsize=12, fontweight="bold")
ax.set_xlabel("Subscriber Tier")
ax.set_ylabel("Number of Creators")
for b in bars:
    ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, str(int(b.get_height())), ha="center", va="bottom", fontsize=9)
plt.xticks(rotation=15)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "creator_subscriber_bands.png", dpi=150)
plt.close()

# Chart 2: Creators per domain
dom_counts = creators["domain"].value_counts().sort_values(ascending=True)
fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.barh(dom_counts.index, dom_counts.values, color="#0d9488")
ax.set_title("Creator Count by Domain (N=300)", fontsize=12, fontweight="bold")
ax.set_xlabel("Number of Creators")
for b in bars:
    ax.text(b.get_width() + 0.5, b.get_y() + b.get_height() / 2, str(int(b.get_width())), va="center", fontsize=9)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "domain_creator_counts.png", dpi=150)
plt.close()

# Chart 3: Domain median views & avg engagement rate
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
d_sorted_v = domain_df.sort_values("median_views", ascending=True)
ax1.barh(d_sorted_v["domain"], d_sorted_v["median_views"], color="#4f46e5")
ax1.set_title("Median Video Views by Domain", fontsize=11, fontweight="bold")
ax1.set_xlabel("Median Views")

d_sorted_e = domain_df.sort_values("avg_engagement_rate_pct", ascending=True)
ax2.barh(d_sorted_e["domain"], d_sorted_e["avg_engagement_rate_pct"], color="#ea580c")
ax2.set_title("Average Engagement Rate (%) by Domain", fontsize=11, fontweight="bold")
ax2.set_xlabel("Avg Engagement Rate (%)")
plt.tight_layout()
plt.savefig(CHARTS_DIR / "domain_median_views_engagement.png", dpi=150)
plt.close()

# Chart 4: Engagement by subscriber tier
tier_eng = merged.groupby("subscriber_tier", as_index=False).agg(
    avg_eng=("engagement_rate_pct", "mean"),
    med_eng=("engagement_rate_pct", "median"),
    avg_vps=("views_per_subscriber", "mean"),
).set_index("subscriber_tier").reindex(tier_order)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
ax1.bar(tier_eng.index, tier_eng["avg_eng"], color="#7c3aed", label="Mean")
ax1.set_title("Mean Engagement Rate (%) by Subscriber Tier", fontsize=11, fontweight="bold")
ax1.set_ylabel("Engagement Rate (%)")
ax1.tick_params(axis="x", rotation=20)

ax2.bar(tier_eng.index, tier_eng["avg_vps"], color="#059669")
ax2.set_title("Mean Views per Subscriber by Tier", fontsize=11, fontweight="bold")
ax2.set_ylabel("Views / Subscriber")
ax2.tick_params(axis="x", rotation=20)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "engagement_by_subscriber_tier.png", dpi=150)
plt.close()

# Chart 5: Monthly video distribution (recent 24 months)
recent_m = monthly.tail(24)
fig, ax = plt.subplots(figsize=(11, 4.5))
ax.bar(recent_m["year_month"], recent_m["video_count"], color="#0284c7")
ax.set_title("Monthly Video Publication Distribution (Last 24 Months)", fontsize=12, fontweight="bold")
ax.set_xlabel("Publication Month")
ax.set_ylabel("Videos Published")
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
plt.savefig(CHARTS_DIR / "monthly_video_distribution.png", dpi=150)
plt.close()

# Chart 6: Log10 distributions of views and likes
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
ax1.hist(np.log10(merged["views_num"].clip(lower=1)), bins=40, color="#2563eb", alpha=0.85)
ax1.set_title("Log10(Views + 1) Distribution (N=12,000)", fontsize=11, fontweight="bold")
ax1.set_xlabel("log10(Views)")
ax1.set_ylabel("Video Count")

ax2.hist(np.log10(merged["likes_num"].clip(lower=1)), bins=40, color="#dc2626", alpha=0.85)
ax2.set_title("Log10(Likes + 1) Distribution (N=12,000)", fontsize=11, fontweight="bold")
ax2.set_xlabel("log10(Likes)")
ax2.set_ylabel("Video Count")
plt.tight_layout()
plt.savefig(CHARTS_DIR / "views_likes_log_distributions.png", dpi=150)
plt.close()

# ---------------------------------------------------------
# SAVE TEXT REPORTS
# ---------------------------------------------------------
summary_lines = [
    "SPEND IT RIGHT - STAGE 1 EXPLORATORY DATA ANALYSIS SUMMARY",
    "=" * 75,
    f"1. DATA STRUCTURE:",
    f"   - master_creators.csv: {c_rows} rows x {c_cols} cols | unique channel_ids={creators['channel_id'].nunique()}",
    f"   - master_videos.csv  : {v_rows} rows x {v_cols} cols | unique video_ids={videos['video_id'].nunique()}",
    f"   - channel_id linkage : all creators in videos={c_in_v}, all videos in creators={v_in_c}",
    "",
    "2. CREATOR ANALYSIS (N=300):",
    f"   - Subscribers: min={creators['subscribers_num'].min():,.0f}, median={creators['subscribers_num'].median():,.0f}, mean={creators['subscribers_num'].mean():,.0f}, max={creators['subscribers_num'].max():,.0f}",
    "   - Subscriber tiers:",
]
for t in tier_order:
    cnt = int(tier_counts[t])
    summary_lines.append(f"     * {t:16s}: {cnt:3d} ({cnt/300*100:.2f}%)")
summary_lines.append("   - Domain counts (12 domains, min=15 Sports, max=37 Gaming):")
for d, cnt in creators["domain"].value_counts().items():
    summary_lines.append(f"     * {d:15s}: {cnt}")

summary_lines.extend([
    "",
    "3. VIDEO PERFORMANCE (N=12,000):",
    f"   - Views   : min={merged['views_num'].min():,.0f}, median={merged['views_num'].median():,.0f}, mean={merged['views_num'].mean():,.1f}, max={merged['views_num'].max():,.0f}",
    f"   - Likes   : min={merged['likes_num'].min():,.0f}, median={merged['likes_num'].median():,.0f}, mean={merged['likes_num'].mean():,.1f}, max={merged['likes_num'].max():,.0f}",
    f"   - Comments: min={merged['comments_num'].min():,.0f}, median={merged['comments_num'].median():,.0f}, mean={merged['comments_num'].mean():,.1f}, max={merged['comments_num'].max():,.0f} (51 missing)",
    "",
    "4. DOMAIN PERFORMANCE (Top/Bottom by Median Views & Avg Engagement):",
    f"   - Highest median views: {domain_df.iloc[0]['domain']} ({domain_df.iloc[0]['median_views']:,.0f})",
    f"   - Lowest median views : {domain_df.iloc[-1]['domain']} ({domain_df.iloc[-1]['median_views']:,.0f})",
    f"   - Highest avg engagement rate: {domain_df.sort_values('avg_engagement_rate_pct', ascending=False).iloc[0]['domain']} ({domain_df.sort_values('avg_engagement_rate_pct', ascending=False).iloc[0]['avg_engagement_rate_pct']:.2f}%)",
    f"   - Lowest avg engagement rate : {domain_df.sort_values('avg_engagement_rate_pct', ascending=True).iloc[0]['domain']} ({domain_df.sort_values('avg_engagement_rate_pct', ascending=True).iloc[0]['avg_engagement_rate_pct']:.2f}%)",
    "   (Note: Observed differences reflect sample composition and channel sizes, not causal domain effects.)",
    "",
    "5. ENGAGEMENT ANALYSIS:",
    f"   - Overall engagement rate ((likes+comments)/views*100): mean={merged['engagement_rate_pct'].mean():.2f}%, median={merged['engagement_rate_pct'].median():.2f}% (51 videos excluded due to missing comments, 8 with 0 views)",
    f"   - Mean views per subscriber: {merged['views_per_subscriber'].mean():.3f} (median={merged['views_per_subscriber'].median():.3f})",
    "",
    "6. DATE AND TIME ANALYSIS:",
    f"   - Earliest published_at: {earliest_pub.isoformat()}",
    f"   - Latest published_at  : {latest_pub.isoformat()}",
    f"   - Total span           : {total_span_days} days (~{total_span_days/365.25:.2f} years)",
    f"   - Creators with >= 365 days of 40-video coverage: {creators_ge_365d} / 300 ({creators_ge_365d/300*100:.2f}%)",
    "   - Distribution note: Heavily skewed toward recent 2026 uploads because each creator contributes their latest 40 videos; high-frequency uploaders span only weeks while low-frequency uploaders span multiple years.",
])

with open(EDA_DIR / "eda_summary.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(summary_lines))

readiness_lines = [
    "SPEND IT RIGHT - DATA QUALITY, LEAKAGE RISKS & ML AGENT READINESS",
    "=" * 75,
    "",
    "1. DATA QUALITY & LEAKAGE RISKS:",
    "   - Missing values: likes=0, views=0, comments=51 (0.425%), descriptions=2684 (22.37%), durations=2 (0.017%), published_at=0.",
    "   - Leakage risks:",
    "     * CURRENT SUBSCRIBERS (master_creators.subscribers): Snapshot at collection time, NOT historical subscriber count at each video's published_at. Using current subscribers to predict historical views introduces target/temporal leakage.",
    "     * CURRENT VIEWS, LIKES, COMMENTS: Snapshot cumulative counts; older videos have had more time to accumulate views/likes/comments than newly published videos (age-exposure bias).",
    "     * VIDEO SEQUENCE (1..40): Encodes relative upload recency within the latest 40 videos, not an intrinsic content feature.",
    "   - Safe pre-publication / content features: domain, title, description (and missing flag), duration, published_at (day-of-week, hour, seasonality), and video_age_days as an exposure control.",
    "   - Historical evaluation note: Accurate historical forecasting requires time-series snapshots or out-of-time splits with age-normalized targets (e.g., views_per_day), not random train/test splits on cumulative totals.",
    "",
    "2. ML AGENT DATA READINESS:",
    "   1) Trend Scout:",
    "      - Role: Detect rising topics, keywords, formats, and high-engagement domains.",
    "      - Usable columns: domain, title, description, published_at, duration, views, likes, comments.",
    "      - Additional data needed: Video tags/topics, audio/transcripts, and multi-timestamp view velocity snapshots.",
    "      - Realistic capability & limits: Can rank current viral topics/keywords and domain engagement rates; cannot measure true velocity without repeated snapshots.",
    "   2) Influencer Intel:",
    "      - Role: Profile and score creators on consistency, audience engagement, and reach.",
    "      - Usable columns: channel_id, creator_name, domain, subscribers, views, likes, comments, published_at, video_sequence.",
    "      - Additional data needed: Audience demographics, brand-safety/sponsored-video labels, and historical subscriber growth.",
    "      - Realistic capability & limits: Strong for cross-sectional creator benchmarking (median views, engagement rate, upload cadence); cannot estimate historical growth rate.",
    "   3) Campaign Auditor:",
    "      - Role: Flag anomalous engagement, disabled comments, or underperforming/outlier campaigns.",
    "      - Usable columns: views, likes, comments, subscribers, engagement_rate, views_per_subscriber, domain.",
    "      - Additional data needed: Campaign spend/CPM, conversion/click data, and sponsored post identifiers.",
    "      - Realistic capability & limits: Can detect statistical anomalies (e.g., abnormal like/view ratios, 0-view or disabled-comment posts); cannot audit ROI without spend data.",
    "   4) Planner:",
    "      - Role: Recommend creator mixes and budget allocations across domains and subscriber tiers.",
    "      - Usable columns: domain, subscribers, median_views, avg_engagement_rate, views_per_subscriber, creator_analysis metrics.",
    "      - Additional data needed: Creator pricing/rate cards and campaign budget constraints.",
    "      - Realistic capability & limits: Can optimize expected reach/engagement per creator tier & domain using median historical baselines; requires pricing data for true cost-per-view optimization.",
]

with open(EDA_DIR / "feature_readiness_report.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(readiness_lines))

print("\n".join(summary_lines))
print("\nEDA outputs saved to:", EDA_DIR)
