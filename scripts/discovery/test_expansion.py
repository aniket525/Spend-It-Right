"""Unit and integrity tests for Project Phoenix Unseen YouTube Creator Expansion.

Verifies all 8 mandatory invariants:
  1. Existing creators never count as unseen.
  2. Duplicate channel IDs cannot inflate counts across domains.
  3. A creator is counted only for domains supported by recent video content
     (channel name or description alone is NEVER sufficient).
  4. Smaller creators (<4,000 subs) are retained and flagged
     `below_minimum_audience_threshold`, excluded from standard recommendations by default.
  5. Missing metrics remain None (never silently converted to 0).
  6. Re-running a completed batch does not create duplicate records.
  7. Interrupted collection resumes from checkpoint without losing completed results.
  8. System never fabricates creators to satisfy a target; API/quota failure is
     recorded explicitly and not treated as a zero-result search.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery import expand_unseen_creators as exp
from scripts.discovery.providers import DiscoveryProviderError


def _make_fake_profile(
    cid: str,
    name: str,
    subs: int | None = 50_000,
    titles: list[str] | None = None,
    descs: list[str] | None = None,
    er_pct: float | None = 4.2,
    avg_views: float | None = 20_000.0,
    channel_desc: str = "",
) -> dict:
    return {
        "platform": "YouTube",
        "channel_id": cid,
        "username": f"@{name.lower().replace(' ', '')}",
        "profile_url": f"https://www.youtube.com/channel/{cid}",
        "creator_name": name,
        "profile_image_url": "",
        "domain": "Technology",
        "subscribers": subs,
        "avg_views": avg_views,
        "median_views": avg_views,
        "engagement_rate_pct": er_pct,
        "recent_posts_count": len(titles) if titles is not None else 4,
        "total_video_count": 40,
        "last_published_at": "2026-12-20T00:00:00Z",
        "recent_titles": titles if titles is not None else [
            "Best smartphone review India 2027",
            "Budget android phone camera test",
            "Flagship laptop unboxing and battery test",
            "Top wireless earbuds review",
        ],
        "recent_descriptions": descs if descs is not None else ["Full tech review and unboxing"] * 4,
        "recent_video_ids": [f"{cid}_v{i}" for i in range(len(titles) if titles is not None else 4)],
        "recent_upload_dates": ["2026-12-20T00:00:00Z"] * (len(titles) if titles is not None else 4),
        "observed_recent_likes_sum": 1200 if er_pct is not None else None,
        "observed_recent_comments_sum": 150 if er_pct is not None else None,
        "channel_description": channel_desc,
        "discovery_source": "youtube_data_api_v3",
        "discovery_query": "test_query",
        "classification": "unseen",
    }


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    # Load one real baseline channel ID from master_creators.csv
    master_df = pd.read_csv(exp.MASTER_CREATORS_PATH)
    baseline_cid = str(master_df.iloc[0]["channel_id"]).strip()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        ck_p = tmp_dir / "checkpoint.json"
        ca_p = tmp_dir / "cache.json"
        rg_p = tmp_dir / "registry.json"
        pl_p = tmp_dir / "placements.json"

        # TEST 1 & 2 & 3 & 4 & 5: Mixed profiles across Technology & Gadgets + Finance & Investment
        class FakeProvider:
            def __init__(self, quota, **kwargs):
                self.quota = quota
                self.calls = 0

            def search_channels(self, query, max_results=25, region_code="IN"):
                self.calls += 1
                self.quota.record("search", exp.QUOTA_COST_SEARCH)
                if "smartphone" in query or "tech" in query or "laptop" in query or "android" in query or "earbuds" in query or "AI" in query:
                    return [baseline_cid, "UC_TECH_OK", "UC_TECH_SMALL", "UC_NAME_ONLY_FAKE", "UC_MISSING_METRICS", "UC_CROSS_DOM"]
                return ["UC_CROSS_DOM", "UC_TECH_OK"]

            def fetch_channel_profiles(self, channel_ids, discovery_query="", domain_hint="", recent_video_limit=12):
                self.quota.record("channels", exp.QUOTA_COST_CHANNELS)
                mapping = {
                    baseline_cid: _make_fake_profile(baseline_cid, "Baseline Existing"),
                    "UC_TECH_OK": _make_fake_profile("UC_TECH_OK", "Tech Reviewer Real", subs=80_000),
                    "UC_TECH_SMALL": _make_fake_profile("UC_TECH_SMALL", "Micro Tech Creator", subs=1_200),
                    "UC_NAME_ONLY_FAKE": _make_fake_profile(
                        "UC_NAME_ONLY_FAKE",
                        "Smartphone Tech Gadgets Official",
                        subs=90_000,
                        channel_desc="Best smartphone tech gadget reviews in India!",
                        titles=[
                            "Delicious paneer butter masala recipe",
                            "Easy evening street food snack",
                            "Quick homemade biryani cooking guide",
                            "Sunday kitchen meal prep",
                        ],
                        descs=["Home cooking vlog"] * 4,
                    ),
                    "UC_MISSING_METRICS": _make_fake_profile(
                        "UC_MISSING_METRICS",
                        "Tech No Likes",
                        subs=25_000,
                        er_pct=None,
                        avg_views=None,
                    ),
                    "UC_CROSS_DOM": _make_fake_profile(
                        "UC_CROSS_DOM",
                        "FinTech India",
                        subs=120_000,
                        titles=[
                            "Best smartphone EMI vs cash stock market investment",
                            "How AI tech gadgets impact mutual fund portfolio",
                            "Nifty 50 tech stocks and laptop tax deduction guide",
                            "Personal finance investing app review for android",
                        ],
                        descs=["Tech gadget and personal finance investing analysis"] * 4,
                    ),
                }
                return [mapping[c] for c in channel_ids if c in mapping]

        with (
            patch.object(exp, "DISCOVERY_DIR", tmp_dir),
            patch.object(exp, "CHECKPOINT_PATH", ck_p),
            patch.object(exp, "CACHE_PATH", ca_p),
            patch.object(exp, "REGISTRY_PATH", rg_p),
            patch.object(exp, "PLACEMENTS_PATH", pl_p),
            patch.object(exp, "QuotaAwareYouTubeProvider", FakeProvider),
        ):
            r1 = exp.run_expansion(
                target_per_domain=5,
                domains=["Technology & Gadgets", "Finance & Investment"],
                sync_db=False,
            )
            reg = json.loads(rg_p.read_text(encoding="utf-8"))
            pl = json.loads(pl_p.read_text(encoding="utf-8"))

            # 1. Existing baseline excluded
            check("1_existing_never_unseen", baseline_cid not in reg and baseline_cid not in pl["Technology & Gadgets"], f"baseline={baseline_cid}")

            # 2. Cross-domain creator counted once globally, placed in both supported domains
            check(
                "2_cross_domain_deduped_globally",
                "UC_CROSS_DOM" in pl["Technology & Gadgets"]
                and "UC_CROSS_DOM" in pl["Finance & Investment"]
                and list(reg.keys()).count("UC_CROSS_DOM") == 1
                and r1["global_unique_unseen_creators"] == 4
                and r1["total_domain_placements"] == 5,
                f"global_unique={r1['global_unique_unseen_creators']}, placements={r1['total_domain_placements']}",
            )

            # 3. Channel name/description alone CANNOT pass domain relevance
            check(
                "3_name_and_bio_alone_rejected",
                "UC_NAME_ONLY_FAKE" not in reg and "UC_NAME_ONLY_FAKE" not in pl["Technology & Gadgets"],
                "UC_NAME_ONLY_FAKE properly rejected",
            )

            # 4. Small creator retained, flagged below_minimum_audience_threshold, excluded from eligible
            check(
                "4_small_creator_retained_but_ineligible",
                "UC_TECH_SMALL" in reg
                and reg["UC_TECH_SMALL"]["below_minimum_audience_threshold"] is True
                and reg["UC_TECH_SMALL"]["eligible_for_recommendations"] is False,
                f"flags={reg.get('UC_TECH_SMALL', {}).get('flags')}",
            )

            # 5. Missing metrics remain None (not 0)
            mm = reg.get("UC_MISSING_METRICS", {})
            check(
                "5_missing_metrics_remain_none",
                mm.get("engagement_rate_pct") is None
                and mm.get("smoothed_engagement_rate_pct") is None
                and mm.get("avg_views") is None
                and mm.get("observed_recent_likes_sum") is None,
                f"er={mm.get('engagement_rate_pct')}, avg_v={mm.get('avg_views')}",
            )

            # 6. Re-running completed batch creates NO duplicate records
            r2 = exp.run_expansion(
                target_per_domain=5,
                domains=["Technology & Gadgets", "Finance & Investment"],
                sync_db=False,
            )
            reg2 = json.loads(rg_p.read_text(encoding="utf-8"))
            pl2 = json.loads(pl_p.read_text(encoding="utf-8"))
            check(
                "6_rerun_idempotent_no_duplicates",
                len(reg2) == len(reg) and len(pl2["Technology & Gadgets"]) == len(pl["Technology & Gadgets"]),
                f"before={len(reg)}, after={len(reg2)}",
            )

            # 8. Never fabricates creators when shortage remains
            check(
                "8_never_fabricates_to_hit_target",
                r2["domains"][0]["validated_unseen"] == 4 and r2["domains"][0]["remaining"] == 1,
                f"tech_unseen={r2['domains'][0]['validated_unseen']}, remaining={r2['domains'][0]['remaining']}",
            )

    # TEST 7 & 8b: Interrupted collection (HTTP 429 quota error) preserves checkpoint & logs failure explicitly
    with tempfile.TemporaryDirectory() as tmp2:
        t2 = Path(tmp2)
        ck2 = t2 / "checkpoint.json"
        ca2 = t2 / "cache.json"
        rg2 = t2 / "registry.json"
        pl2 = t2 / "placements.json"

        class FailingAfterFirstQueryProvider:
            def __init__(self, quota, **kwargs):
                self.quota = quota
                self.n = 0

            def search_channels(self, query, max_results=25, region_code="IN"):
                self.n += 1
                if self.n == 1:
                    self.quota.record("search", exp.QUOTA_COST_SEARCH)
                    return ["UC_SAVED_BEFORE_429"]
                raise DiscoveryProviderError("YouTube API HTTP 429 on search (quota or availability limit).")

            def fetch_channel_profiles(self, channel_ids, discovery_query="", domain_hint="", recent_video_limit=12):
                self.quota.record("channels", exp.QUOTA_COST_CHANNELS)
                return [_make_fake_profile("UC_SAVED_BEFORE_429", "Saved Before Halt", subs=60_000)]

        with (
            patch.object(exp, "DISCOVERY_DIR", t2),
            patch.object(exp, "CHECKPOINT_PATH", ck2),
            patch.object(exp, "CACHE_PATH", ca2),
            patch.object(exp, "REGISTRY_PATH", rg2),
            patch.object(exp, "PLACEMENTS_PATH", pl2),
            patch.object(exp, "QuotaAwareYouTubeProvider", FailingAfterFirstQueryProvider),
        ):
            r_halt = exp.run_expansion(target_per_domain=5, domains=["Technology & Gadgets"], sync_db=False)
            reg_h = json.loads(rg2.read_text(encoding="utf-8"))
            check(
                "7_interrupted_run_preserves_checkpoint_and_logs_429",
                "UC_SAVED_BEFORE_429" in reg_h and len(r_halt["failed_queries"]) >= 1 and "429" in r_halt["failed_queries"][0]["error"],
                f"saved={list(reg_h.keys())}, failed={len(r_halt['failed_queries'])}",
            )

    # TEST 9: Ambiguous single-word keywords rejected across affected domains
    ambig_travel = _make_fake_profile(
        "UC_AMBIG_TRAVEL",
        "Solo Flight Vlogger",
        titles=[
            "Business class flight review and boarding gate tour",
            "First class meal course and brand lounge explained",
            "Learn how to pick a camera reel for my iso trip",
            "History of airline growth and brand strategy",
        ],
        descs=["Travel airline experience"] * 4,
    )
    ok_edu, meta_edu = exp.verify_video_content_relevance(ambig_travel, "Education & Learning")
    ok_biz, meta_biz = exp.verify_video_content_relevance(ambig_travel, "Business & Entrepreneurship")
    ok_pho, meta_pho = exp.verify_video_content_relevance(ambig_travel, "Photography & Creativity")
    check(
        "9_ambiguous_single_words_rejected",
        (not ok_edu) and (not ok_biz) and (not ok_pho)
        and meta_edu["audit_status"] == "rejected_irrelevant"
        and meta_biz["audit_status"] == "rejected_irrelevant"
        and meta_pho["audit_status"] == "rejected_irrelevant",
        f"edu={meta_edu['audit_status']}, biz={meta_biz['audit_status']}, pho={meta_pho['audit_status']}",
    )

    # TEST 10: Two-signal & strong multi-word phrase relevance passes
    good_photo = _make_fake_profile(
        "UC_GOOD_PHOTO",
        "LensCraft India",
        titles=[
            "Street photography tips with lightroom tutorial",
            "Color grading in davinci resolve for portrait photography",
            "Best wedding photography lighting setup guide",
            "Video editing premiere pro beginner tutorial",
        ],
        descs=["Photography and filmmaking tutorials"] * 4,
    )
    ok_gp, meta_gp = exp.verify_video_content_relevance(good_photo, "Photography & Creativity")
    check(
        "10_two_signal_and_strong_phrase_passes",
        ok_gp and meta_gp["audit_status"] == "validated_relevant" and meta_gp["distinct_keywords"] >= 2,
        f"status={meta_gp['audit_status']}, kws={meta_gp['matched_keywords'][:4]}",
    )

    # TEST 11: Single keyword in multiple videos goes to needs_manual_review (not validated!)
    weak_single = _make_fake_profile(
        "UC_WEAK_SINGLE",
        "General Lifestyle",
        titles=[
            "My weekend vlog with photography",
            "Daily tea time and photography",
            "Sunday market walk",
            "Cleaning my room",
        ],
        descs=["Random daily vlog"] * 4,
    )
    ok_ws, meta_ws = exp.verify_video_content_relevance(weak_single, "Photography & Creativity")
    check(
        "11_single_keyword_needs_manual_review_not_validated",
        (not ok_ws) and meta_ws["audit_status"] == "needs_manual_review",
        f"status={meta_ws['audit_status']}, reason={meta_ws['reason']}",
    )

    # TEST 12: Re-audit preserves canonical creator record when an invalid domain placement is removed
    with tempfile.TemporaryDirectory() as tmp3:
        t3 = Path(tmp3)
        ck3 = t3 / "checkpoint.json"
        rg3 = t3 / "registry.json"
        pl3 = t3 / "placements.json"
        rec_a = _make_fake_profile("UC_KEEP_ME", "Keep Canon", subs=55_000)
        rec_a["domain_tags"] = ["Technology & Gadgets", "Photography & Creativity"]
        rec_a["eligible_for_recommendations"] = True
        rec_a["below_minimum_audience_threshold"] = False
        rg3.write_text(json.dumps({"UC_KEEP_ME": rec_a}), encoding="utf-8")
        pl_init = {d: [] for d in exp.DOMAIN_SPECS}
        pl_init["Technology & Gadgets"] = ["UC_KEEP_ME"]
        pl_init["Photography & Creativity"] = ["UC_KEEP_ME"]
        pl3.write_text(json.dumps(pl_init), encoding="utf-8")
        ck3.write_text(json.dumps({"quota": {"total_units_used": 0}}), encoding="utf-8")

        with (
            patch.object(exp, "DISCOVERY_DIR", t3),
            patch.object(exp, "CHECKPOINT_PATH", ck3),
            patch.object(exp, "REGISTRY_PATH", rg3),
            patch.object(exp, "PLACEMENTS_PATH", pl3),
        ):
            audit = exp.reaudit_existing_placements(target_per_domain=50, sync_db=False)
            reg_after = json.loads(rg3.read_text(encoding="utf-8"))
            pl_after = json.loads(pl3.read_text(encoding="utf-8"))
            check(
                "12_reaudit_preserves_record_removes_invalid_placement",
                "UC_KEEP_ME" in reg_after
                and "UC_KEEP_ME" in pl_after["Technology & Gadgets"]
                and "UC_KEEP_ME" not in pl_after["Photography & Creativity"]
                and audit["removed_invalid_placements"] == 1,
                f"tags_after={reg_after['UC_KEEP_ME']['domain_tags']}, removed={audit['removed_invalid_placements']}",
            )

    print(f"\nSUMMARY: {passed}/{total} expansion integrity tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
