"""P2-B End-to-End Integration Tests for Campaign Auditor P2 + Abstention (tau=0.30)."""

import os
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "campaign_auditor"))
from campaign_auditor_agent import CampaignAuditorAgent


def make_posts(n=12, title="xyz", desc="", likes=200, views=10000, comments=None):
    rows = []
    start = pd.Timestamp("2026-07-01T00:00:00Z")
    for i in range(n):
        mult = 1.0 + 0.08 * ((i % 5) - 2)
        c_val = comments if comments is not None else int(round(50 * mult))
        rows.append({
            "published_at": (start + pd.Timedelta(days=i * 5)).isoformat(),
            "title": title,
            "description": desc,
            "views": int(round(views * mult)),
            "likes": int(round(likes * mult)) if likes < views else likes,
            "comments": c_val,
        })
    return rows


def main():
    passed = 0
    total = 0

    def check(name, cond, detail=""):
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}: {detail}")
        if cond:
            passed += 1

    # 1. Default P1 mode (flag OFF)
    os.environ.pop("CAMPAIGN_AUDITOR_P2_ENABLED", None)
    a_def = CampaignAuditorAgent()
    check(
        "01_default_flag_off_uses_p1",
        a_def.classifier_mode == "p1_default" and a_def.content_clf_name == "content_classifier_p1.joblib" and a_def.confidence_threshold is None,
        f"mode={a_def.classifier_mode}, clf={a_def.content_clf_name}",
    )

    # 2. Env flag ON selects P2 with tau=0.30
    os.environ["CAMPAIGN_AUDITOR_P2_ENABLED"] = "true"
    a_env = CampaignAuditorAgent()
    os.environ.pop("CAMPAIGN_AUDITOR_P2_ENABLED", None)
    check(
        "02_env_flag_on_uses_p2_tau_0_30",
        a_env.classifier_mode == "p2_abstention" and a_env.content_clf_name == "content_classifier_p2.joblib" and a_env.confidence_threshold == 0.30,
        f"mode={a_env.classifier_mode}, clf={a_env.content_clf_name}, tau={a_env.confidence_threshold}",
    )

    a_p2 = CampaignAuditorAgent(use_p2=True, confidence_threshold=0.30)

    # 3. All-abstaining creator (short/ambiguous titles, empty descriptions)
    amb_posts = make_posts(12, title="happy day #shorts #viral", desc="")
    r_amb = a_p2.audit({"creator_name": "AmbTest", "domain": "Technology"}, amb_posts, {"topics": ["technology"]}, "2026-10-01T00:00:00Z")
    ta = r_amb["trust_assessment"]
    cs = r_amb["campaign_suitability"]
    ab = r_amb["abstention_summary"]
    check(
        "03_all_abstaining_explicit_status_no_domain_penalty",
        cs["classified_domain"] == "ambiguous_low_confidence"
        and ab["classification_status"] == "insufficient_confident_predictions"
        and ta["confidence"] == "LOW_CLASSIFICATION_EVIDENCE"
        and ta["evidence"]["z_topic_shift"] is None
        and ab["abstained_posts"] == 12,
        f"dom={cs['classified_domain']}, status={ab['classification_status']}, conf={ta['confidence']}, abst={ab['abstained_posts']}/12, z_topic={ta['evidence']['z_topic_shift']}",
    )

    # 4. Abstention MUST NOT bypass inflated-likes fraud check
    fraud_likes = make_posts(12, title="happy day #shorts #viral", desc="", views=10000, likes=9500)
    r_fl = a_p2.audit({"creator_name": "FraudLikes", "domain": "Technology"}, fraud_likes, {"topics": ["technology"]}, "2026-10-01T00:00:00Z")
    check(
        "04_abstention_cannot_bypass_like_fraud",
        r_fl["trust_assessment"]["trust_category"] == "LOW_TRUST"
        and any("like-to-view" in x for x in r_fl["trust_assessment"]["anomalies_detected"]),
        f"score={r_fl['trust_assessment']['trust_score']}, cat={r_fl['trust_assessment']['trust_category']}",
    )

    # 5. Abstention MUST NOT bypass constant-comment fraud check
    fraud_cmt = make_posts(12, title="happy day #shorts #viral", desc="", views=10000, likes=200, comments=1234)
    r_fc = a_p2.audit({"creator_name": "FraudComments", "domain": "Technology"}, fraud_cmt, {"topics": ["technology"]}, "2026-10-01T00:00:00Z")
    check(
        "05_abstention_cannot_bypass_comment_fraud",
        r_fc["trust_assessment"]["trust_category"] != "HIGH_TRUST"
        and any("comment" in x.lower() for x in r_fc["trust_assessment"]["anomalies_detected"]),
        f"score={r_fc['trust_assessment']['trust_score']}, cat={r_fc['trust_assessment']['trust_category']}",
    )

    # 6. Mixed confident + abstained videos (using real Education videos + ambiguous Shorts)
    vdf = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    cdf = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    edu_sample = vdf[vdf["domain"] == "Education"].head(7)
    mixed = [
        {
            "published_at": "",
            "title": str(r["title_clean"]),
            "description": str(r["description_clean"] or ""),
            "views": 10000,
            "likes": 250,
            "comments": 40 + i,
        }
        for i, (_, r) in enumerate(edu_sample.iterrows())
    ]
    mixed += make_posts(5, title="ok #shorts", desc="")
    # Fix timestamps to be strictly ordered
    start = pd.Timestamp("2026-07-01T00:00:00Z")
    for idx, row in enumerate(mixed):
        row["published_at"] = (start + pd.Timedelta(days=idx * 5)).isoformat()
    r_mix = a_p2.audit({"creator_name": "MixedTest", "domain": "Education"}, mixed, {"topics": ["education"]}, "2026-10-01T00:00:00Z")
    abm = r_mix["abstention_summary"]
    check(
        "06_mixed_confident_and_abstained_tracked",
        abm["confident_posts"] > 0 and abm["abstained_posts"] > 0 and (abm["confident_posts"] + abm["abstained_posts"] == 12),
        f"conf={abm['confident_posts']}, abst={abm['abstained_posts']}, cov={abm['coverage']}, status={abm['classification_status']}",
    )

    # 7. Real creator: The Mobile Indian (P1 vs P2)
    tmi = cdf[cdf["creator_name"].str.contains("Mobile Indian", case=False, na=False)].iloc[0]
    tmi_h = vdf[vdf["channel_id"] == tmi["channel_id"]].to_dict("records")
    r_tmi_p1 = a_def.audit(tmi.to_dict(), tmi_h, {"topics": ["gaming", "technology"]}, "2026-10-01T00:00:00Z")
    r_tmi_p2 = a_p2.audit(tmi.to_dict(), tmi_h, {"topics": ["gaming", "technology"]}, "2026-10-01T00:00:00Z")
    check(
        "07_the_mobile_indian_safe_in_p1_and_p2",
        r_tmi_p1["trust_assessment"]["trust_score"] >= 80.0 and r_tmi_p2["trust_assessment"]["trust_score"] >= 80.0,
        f"P1={r_tmi_p1['trust_assessment']['trust_score']} ({r_tmi_p1['campaign_suitability']['classified_domain']}) | "
        f"P2={r_tmi_p2['trust_assessment']['trust_score']} ({r_tmi_p2['campaign_suitability']['classified_domain']}, "
        f"conf={r_tmi_p2['abstention_summary']['confident_posts']}, abst={r_tmi_p2['abstention_summary']['abstained_posts']}, "
        f"cov={r_tmi_p2['abstention_summary']['coverage']})",
    )

    # 8. Real-dataset creator-level abstention check (130 dev creators, < 2026-09-15)
    dev_seen = 0
    full_cov_creators = 0
    insuff_creators = 0
    all_abst_creators = 0
    for _, crow in cdf.iterrows():
        if dev_seen >= 130:
            break
        hp = vdf[(vdf["channel_id"] == crow["channel_id"]) & (pd.to_datetime(vdf["published_at"], utc=True) < pd.Timestamp("2026-09-15T00:00:00Z"))]
        if len(hp) < 6:
            continue
        dev_seen += 1
        res = a_p2.audit(crow.to_dict(), hp.to_dict("records"), {"topics": [str(crow["domain"]).lower()]}, "2026-09-15T00:00:00Z")
        ab_c = res["abstention_summary"]
        if ab_c["classification_status"] == "sufficient_confident_predictions":
            full_cov_creators += 1
        else:
            insuff_creators += 1
        if ab_c["confident_posts"] == 0:
            all_abst_creators += 1
    check(
        "08_creator_level_abstention_measured",
        dev_seen == 130,
        f"n={dev_seen}, sufficient={full_cov_creators}, insufficient={insuff_creators}, all_abstained={all_abst_creators}",
    )

    print(f"\nSUMMARY: {passed}/{total} P2-B integration tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
