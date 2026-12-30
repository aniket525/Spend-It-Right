import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
CREATORS_FILE = BASE_DIR / "data" / "verified_batch14.csv"
VIDEOS_FILE = BASE_DIR / "data" / "raw" / "youtube_videos_batch14.csv"

PREV_CREATOR_FILES = [
    BASE_DIR / "data" / "corrected_creators.csv",
    BASE_DIR / "data" / "verified_batch7.csv",
    BASE_DIR / "data" / "verified_batch8.csv",
    BASE_DIR / "data" / "verified_batch9.csv",
    BASE_DIR / "data" / "verified_batch10.csv",
    BASE_DIR / "data" / "verified_batch11.csv",
    BASE_DIR / "data" / "verified_batch12.csv",
    BASE_DIR / "data" / "verified_batch13.csv",
    BASE_DIR / "data" / "master_creators.csv",
]


def main() -> int:
    c_df = pd.read_csv(CREATORS_FILE)
    v_df = pd.read_csv(VIDEOS_FILE)

    failures = []

    print("\nBATCH 14 COMPLETE VALIDATION REPORT")
    print("=" * 65)

    n_creators = len(c_df)
    subs = pd.to_numeric(c_df["subscribers"], errors="coerce")
    gt_4000 = int((subs > 4000).sum())
    gte_10k_pct = float((subs >= 10000).mean() * 100)
    in_10k_249k = int(((subs >= 10000) & (subs <= 249999)).sum())
    gte_40_avail = int((pd.to_numeric(c_df["available_video_count"], errors="coerce") >= 40).sum())
    dup_cids = int(c_df["channel_id"].duplicated().sum())
    dup_handles = int(c_df["handle"].astype(str).str.lower().duplicated().sum())

    prev_cids = set()
    for pf in PREV_CREATOR_FILES:
        if pf.exists():
            pdf = pd.read_csv(pf)
            prev_cids.update(pdf["channel_id"].dropna().astype(str).str.strip())
    cross_dups = len(set(c_df["channel_id"].astype(str).str.strip()) & prev_cids)

    print(f"[{'PASS' if n_creators == 23 else 'FAIL'}] Verified creators: {n_creators} (expected 23)")
    print(f"[{'PASS' if gt_4000 == 23 else 'FAIL'}] Creators > 4,000 subs: {gt_4000}/23")
    print(f"[{'PASS' if gte_10k_pct >= 80 else 'FAIL'}] Creators >= 10,000 subs: {gte_10k_pct:.2f}% (target >= 80%)")
    print(f"[{'PASS' if in_10k_249k >= 19 else 'WARN'}] Creators in 10k-249k: {in_10k_249k} (target >= 19)")
    print(f"[{'PASS' if gte_40_avail == 23 else 'FAIL'}] Creators >= 40 available videos: {gte_40_avail}/23")
    print(f"[{'PASS' if dup_cids == 0 and dup_handles == 0 and cross_dups == 0 else 'FAIL'}] Duplicate creators (internal/cross): {dup_cids}/{dup_handles}/{cross_dups}")

    if n_creators != 23 or gt_4000 != 23 or gte_10k_pct < 80 or gte_40_avail != 23 or dup_cids or dup_handles or cross_dups:
        failures.append("Creator validation failed")

    print("\nSubscriber Distribution:")
    print(f"  4,001 - 9,999     : {int(((subs >= 4001) & (subs <= 9999)).sum())}")
    print(f"  10,000 - 49,999   : {int(((subs >= 10000) & (subs <= 49999)).sum())}")
    print(f"  50,000 - 249,999  : {int(((subs >= 50000) & (subs <= 249999)).sum())}")
    print(f"  250,000 - 999,999 : {int(((subs >= 250000) & (subs <= 999999)).sum())}")
    print(f"  >= 1,000,000      : {int((subs >= 1000000).sum())}")

    n_videos = len(v_df)
    counts = v_df.groupby("channel_id").size()
    lt_40 = int((counts != 40).sum())
    dup_vids = int(v_df["video_id"].duplicated().sum())

    likes_num = pd.to_numeric(v_df["likes"], errors="coerce")
    null_likes = int(likes_num.isna().sum())
    zero_likes = int((likes_num == 0).sum())

    seq_ok = True
    order_ok = True
    v_df["_pub"] = pd.to_datetime(v_df["published_at"], utc=True, errors="coerce")
    for cid, grp in v_df.groupby("channel_id"):
        seqs = sorted(grp["video_sequence"].tolist())
        if seqs != list(range(1, len(grp) + 1)):
            seq_ok = False
        grp_s = grp.sort_values("video_sequence")
        dates = grp_s["_pub"].tolist()
        if any(pd.isna(d) for d in dates) or dates != sorted(dates, reverse=True):
            order_ok = False

    print(f"\n[{'PASS' if n_videos == 920 else 'FAIL'}] Total videos: {n_videos} (expected 920)")
    print(f"[{'PASS' if lt_40 == 0 else 'FAIL'}] Creators with != 40 videos: {lt_40}")
    print(f"[{'PASS' if dup_vids == 0 else 'FAIL'}] Duplicate video IDs: {dup_vids}")
    print(f"[{'PASS' if null_likes == 0 else 'FAIL'}] Missing/null likes: {null_likes} (genuine 0-like videos: {zero_likes})")
    print(f"[{'PASS' if seq_ok else 'FAIL'}] Continuous sequence 1..40: {seq_ok}")
    print(f"[{'PASS' if order_ok else 'FAIL'}] Newest-to-oldest date ordering: {order_ok}")

    if n_videos != 920 or lt_40 != 0 or dup_vids != 0 or null_likes != 0 or not seq_ok or not order_ok:
        failures.append("Video validation failed")

    print("\nMissing Values Report:")
    print(f"  Missing views: {int(v_df['views'].isna().sum())}")
    print(f"  Missing comments: {int(v_df['comments'].isna().sum())}")
    print(f"  Missing descriptions: {int(v_df['description'].isna().sum())}")
    print(f"  Missing durations: {int(v_df['duration'].isna().sum())}")
    print(f"  Missing published_at: {int(v_df['published_at'].isna().sum())}")

    print("\nDomain Distribution (Creators):")
    print(c_df["domain"].value_counts().to_string())

    print("=" * 65)
    print("FINAL STATUS:", "PASS" if not failures else f"FAIL ({failures})")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
