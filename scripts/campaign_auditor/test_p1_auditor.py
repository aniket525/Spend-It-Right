"""Permanent P1-A regression tests for Campaign Auditor engagement integrity,
spike explanations, word-boundary matching, and real training-creator FPR check.
"""
import json
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from campaign_auditor_agent import CampaignAuditorAgent


def make_h(n=24, base_v=10_000.0, lr=0.04, cr=0.005, comments_val=None, spike_k=0, spike_m=1.0,
           title="Tech smartphone review", desc="Camera and battery test.", omit_desc=False):
    end = pd.to_datetime("2026-09-28T00:00:00Z", utc=True)
    rows = []
    for i in range(n):
        v = base_v * (spike_m if (spike_k > 0 and i >= n - spike_k) else 1.0)
        # Add realistic organic variation unless constant comments are explicitly requested
        organic_mult = 0.70 + 0.05 * ((i * 7) % 13)
        c_val = (v * cr * organic_mult) if comments_val is None else comments_val
        rows.append({
            "video_id": f"V{i}",
            "channel_id": "UC_T",
            "title": f"{title} #{i}",
            "description": "" if omit_desc else f"{desc} ep {i}",
            "published_at": (end - pd.Timedelta(days=(n - 1 - i) * 3)).isoformat(),
            "views": v,
            "likes": v * lr,
            "comments": c_val,
        })
    return rows


def main():
    agent = CampaignAuditorAgent()
    c = {"channel_id": "UC_T", "creator_name": "Test", "domain": "Technology", "subscribers": 50_000}
    b = {"topics": ["technology", "smartphone", "review"], "avoid": ["gambling"]}

    r1 = agent.audit(c, make_h(), b, "2026-10-01T00:00:00Z")
    r2 = agent.audit(c, make_h(lr=0.95, cr=0.25), b, "2026-10-01T00:00:00Z")
    r3 = agent.audit(c, make_h(spike_k=5, spike_m=5.0), b, "2026-10-01T00:00:00Z")
    r4 = agent.audit(c, make_h(comments_val=1234), b, "2026-10-01T00:00:00Z")
    h5 = make_h(lr=0.01)
    for i in range(12, 24):
        h5[i]["likes"] = 8500.0
    r5 = agent.audit(c, h5, b, "2026-10-01T00:00:00Z")
    h6 = make_h(omit_desc=True)
    for x in h6:
        x["comments"] = None
    r6 = agent.audit(c, h6, b, "2026-10-01T00:00:00Z")
    try:
        agent.audit(c, make_h(n=4), b, "2026-10-01T00:00:00Z")
        r7_ok = False
    except ValueError:
        r7_ok = True
    h8 = make_h(n=12, title="Cooking dal tadka recipe", desc="She said I should read this recipe.")
    r8 = agent.audit({"channel_id": "UC_C", "creator_name": "Cook", "domain": "Food", "subscribers": 50_000}, h8, {"topics": ["ai"], "avoid": ["ad"]}, "2026-10-01T00:00:00Z")
    h9 = make_h(n=12, title="Best AI tools review", desc="Never promote gambling apps.")
    r9 = agent.audit(c, h9, {"topics": ["ai"], "avoid": ["gambling"]}, "2026-10-01T00:00:00Z")
    h10 = make_h(lr=0.90, comments_val=500, spike_k=5, spike_m=6.0)
    for x in h10[-5:]:
        x["title"] = "Paneer butter masala recipe"
        x["description"] = "Kitchen curry cooking spices."
    r10 = agent.audit(c, h10, b, "2026-10-01T00:00:00Z")

    checks = [
        ("01_normal_HIGH_TRUST", r1["trust_assessment"]["trust_category"] == "HIGH_TRUST" and r1["trust_assessment"]["anomalies_detected"] == ["None"], r1["trust_assessment"]),
        ("02_95pct_likes_NOT_HIGH_TRUST", r2["trust_assessment"]["trust_category"] != "HIGH_TRUST" and "like-to-view" in str(r2["trust_assessment"]["anomalies_detected"]), r2["trust_assessment"]),
        ("03_5x_spike_has_anomaly_explanation", r3["trust_assessment"]["anomalies_detected"] != ["None"] and "spike" in str(r3["trust_assessment"]["anomalies_detected"]).lower(), r3["trust_assessment"]),
        ("04_constant_1234_comments_NOT_HIGH_TRUST", r4["trust_assessment"]["trust_category"] != "HIGH_TRUST" and "comment" in str(r4["trust_assessment"]["anomalies_detected"]).lower(), r4["trust_assessment"]),
        ("05_like_ratio_shift_1_to_85_NOT_HIGH_TRUST", r5["trust_assessment"]["trust_category"] != "HIGH_TRUST" and "like-to-view" in str(r5["trust_assessment"]["anomalies_detected"]).lower(), r5["trust_assessment"]),
        ("06_missing_desc_comments_safe", r6["trust_assessment"]["trust_category"] == "HIGH_TRUST" and r6["trust_assessment"]["evidence"]["comment_count_cv"] is None, r6["trust_assessment"]),
        ("07_small_dataset_4_posts_rejected", r7_ok, "ValueError raised"),
        ("08_no_substring_fp_ai_said_ad_read", r8["campaign_suitability"]["topic_matches"] == [] and r8["campaign_suitability"]["avoid_hits"] == [], r8["campaign_suitability"]),
        ("09_real_token_match_ai_and_gambling", r9["campaign_suitability"]["topic_matches"] == ["ai"] and r9["campaign_suitability"]["avoid_hits"] == ["gambling"], r9["campaign_suitability"]),
        ("10_combined_signals_LOW_TRUST", r10["trust_assessment"]["trust_category"] == "LOW_TRUST" and len(r10["trust_assessment"]["anomalies_detected"]) >= 3, r10["trust_assessment"]),
    ]
    for name, ok, info in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: score={info.get('trust_score') if isinstance(info, dict) else info} | {info.get('anomalies_detected', info) if isinstance(info, dict) else ''}")

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"CLF_USED={agent.content_clf_name} | PASSED={passed}/{len(checks)}")

    # Check real training-creator engagement-flag rate (< final_test_start, NO final_test!)
    with open(BASE_DIR / "reports" / "compliance" / "reproducibility_config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)
    unseen = set(pd.read_csv(BASE_DIR / cfg["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
    ft_start = pd.Timestamp(cfg["date_splits_utc"]["final_test_start_inclusive"])
    cdf = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    vdf = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    vdf["published_dt"] = pd.to_datetime(vdf["published_at"], utc=True, errors="coerce")
    dev_v = vdf[(~vdf["channel_id"].astype(str).str.strip().isin(unseen)) & (vdf["published_dt"] < ft_start)]
    n_real = n_eng_flag = n_low = 0
    for cid, grp in dev_v.groupby("channel_id"):
        if len(grp) < 10:
            continue
        crow = cdf[cdf["channel_id"] == cid].iloc[0].to_dict()
        ar = agent.audit(crow, grp.to_dict(orient="records"), {"topics": [str(crow["domain"]).lower()], "avoid": []}, ft_start.isoformat())
        n_real += 1
        if ar["trust_assessment"]["evidence"]["z_engagement"] > 0:
            n_eng_flag += 1
        if ar["trust_assessment"]["trust_score"] < 35.0:
            n_low += 1
    print(f"REAL_DEV_CREATORS_CHECKED={n_real} | ENG_FLAGGED={n_eng_flag} ({n_eng_flag/max(n_real,1):.1%}) | LOW_TRUST_LT35={n_low} ({n_low/max(n_real,1):.1%})")
    if passed != len(checks):
        sys.exit(1)


if __name__ == "__main__":
    main()
