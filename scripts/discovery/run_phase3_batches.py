"""Project Phoenix Phase 3: Resumable Primary-Domain Unique Unseen Creator Expansion.

Strictly enforces:
  - 50 DISTINCT, GLOBALLY UNIQUE unseen YouTube channels per domain (500 total unique).
  - Exactly ONE `primary_domain` per creator for target counting (secondary tags preserved
    as metadata in `secondary_domain_tags`, NEVER double-counted).
  - Zero cross-domain target-filling: every channel counts toward at most one domain.
  - Strict two-signal recent-video-content relevance verification (no name/bio-only matches).
  - Reuses existing YouTubeDataAPIProvider, QuotaTracker, CreatorDeduplicator,
    validate_and_predict_creator, score_and_rank_creators, and SQLite persistence.
  - Stops cleanly on quota cap / HTTP 403 / 429 and checkpoints after every query.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery import expand_unseen_creators as exp
from scripts.discovery.deduplicator import (
    compute_identity_key,
    normalize_handle,
    normalize_text,
    normalize_url,
)
from scripts.discovery.providers import DiscoveryProviderError
from scripts.discovery.ranker import score_and_rank_creators
from scripts.discovery.validator_and_predictor import DEFAULT_MIN_SUBSCRIBERS, validate_and_predict_creator

# Exact user-specified Phase 3 priority order (largest shortages first)
PRIORITY_ORDER = [
    "Photography & Creativity",
    "Education & Learning",
    "Travel & Tourism",
    "Gaming & Entertainment",
    "Food & Lifestyle",
    "Business & Entrepreneurship",
    "Finance & Investment",
    "Fitness & Nutrition",
    "Technology & Gadgets",
    "Beauty & Skincare",
]

# Extra focused Indian YouTube discovery queries used ONLY in Phase 3 when expanding toward 50 unique channels
EXTRA_QUERIES: dict[str, list[str]] = {
    "Photography & Creativity": [
        "India camera lens review photography",
        "Indian wedding photography behind the scenes",
        "India color grading davinci resolve hindi",
        "Indian cinematic filmmaking tips",
        "India photo editing photoshop hindi",
    ],
    "Education & Learning": [
        "India maths physics lecture youtube channel",
        "Indian NEET biology chemistry teacher",
        "India UPSC current affairs lecture",
        "India python coding tutorial hindi",
        "Indian JEE mains preparation channel",
    ],
    "Travel & Tourism": [
        "India ladakh kashmir travel vlog",
        "India goa kerala travel itinerary",
        "India backpacking budget travel hindi",
        "India himachal trekking vlog",
        "Indian solo traveler europe vlog",
    ],
    "Gaming & Entertainment": [
        "India valorant esports gameplay hindi",
        "India free fire gameplay youtuber",
        "India gta 5 RP gaming hindi",
        "India minecraft survival hindi",
        "Indian pc gaming walkthrough channel",
    ],
    "Food & Lifestyle": [
        "India vegetarian dinner recipes hindi",
        "Indian bakery cake dessert recipes",
        "India south indian cooking channel",
        "Indian street food review delhi mumbai",
        "India quick breakfast tiffin recipes",
    ],
    "Business & Entrepreneurship": [
        "India startup founder podcast interview",
        "Indian business ideas manufacturing hindi",
        "India ecommerce amazon flipkart seller",
        "India digital marketing agency tips",
        "Indian shark tank business analysis",
    ],
    "Finance & Investment": [
        "India stock market analysis hindi",
        "Indian index fund SIP investment guide",
        "India income tax ITR filing guide",
        "Indian credit card review finance",
        "India retirement planning NPS PPF",
    ],
    "Fitness & Nutrition": [
        "India home workout fat loss hindi",
        "Indian gym diet plan protein",
        "India bodybuilding hypertrophy tips",
        "Indian yoga stretching beginner",
        "India weight loss nutritionist channel",
    ],
    "Technology & Gadgets": [
        "India budget smartphone comparison hindi",
        "Indian pc build graphics card review",
        "India gaming laptop review hindi",
        "Indian smartwatch earbuds unboxing",
        "India iphone samsung camera comparison",
    ],
    "Beauty & Skincare": [
        "India acne skincare dermatologist hindi",
        "Indian makeup artist bridal tutorial",
        "India sunscreen review oily skin",
        "Indian hairfall haircare routine",
        "India affordable skincare products",
    ],
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def reconcile_primary_domains(
    registry: dict[str, dict[str, Any]],
    placements: dict[str, list[str]],
) -> dict[str, Any]:
    """Assign every creator with >=1 validated domain placement to EXACTLY ONE primary domain.

    Preserves secondary domain tags as metadata (`secondary_domain_tags`).
    Never deletes canonical creator records.
    """
    primary_map: dict[str, list[str]] = {d: [] for d in PRIORITY_ORDER}
    assigned_primary: dict[str, str] = {}
    reassignments: list[dict[str, Any]] = []

    # Build deterministic candidate tags per creator from existing placements (respecting domain_tags order)
    for cid, rec in registry.items():
        # Gather all domains where this creator currently sits in placements
        placed_doms = [d for d in PRIORITY_ORDER if cid in (placements.get(d) or [])]
        if not placed_doms:
            rec["primary_domain"] = None
            rec["secondary_domain_tags"] = []
            continue
        # Prefer existing primary_domain if still valid, else first domain in domain_tags, else first placed
        existing_prim = rec.get("primary_domain")
        if existing_prim and existing_prim in placed_doms:
            prim = existing_prim
        else:
            tag_order = [t for t in (rec.get("domain_tags") or []) if t in placed_doms]
            prim = tag_order[0] if tag_order else placed_doms[0]
        sec = [d for d in placed_doms if d != prim]
        rec["primary_domain"] = prim
        rec["secondary_domain_tags"] = sec
        assigned_primary[cid] = prim
        primary_map[prim].append(cid)
        if sec:
            reassignments.append({
                "channel_id": cid,
                "creator_name": rec.get("creator_name", cid),
                "primary_domain": prim,
                "secondary_domain_tags": sec,
            })

    return {
        "primary_placements": primary_map,
        "unique_validated_total": len(assigned_primary),
        "reassigned_cross_domain": reassignments,
    }


def build_phase3_table(
    registry: dict[str, dict[str, Any]],
    primary_placements: dict[str, list[str]],
    target: int = 50,
) -> list[dict[str, Any]]:
    rows = []
    for dom in PRIORITY_ORDER:
        cids = list(dict.fromkeys(primary_placements.get(dom, [])))
        elig = sum(1 for c in cids if registry.get(c, {}).get("eligible_for_recommendations"))
        b4k = sum(1 for c in cids if registry.get(c, {}).get("below_minimum_audience_threshold"))
        rows.append({
            "domain": dom,
            "target": target,
            "validated_unique": len(cids),
            "campaign_eligible": elig,
            "below_4k": b4k,
            "remaining": max(0, target - len(cids)),
        })
    return rows


def print_phase3_table(
    rows: list[dict[str, Any]],
    label: str,
    quota_dict: dict[str, Any] | None = None,
    stats: dict[str, int] | None = None,
) -> None:
    print("\n" + "=" * 92)
    print(label)
    print("=" * 92)
    print(f"{'Domain':<30} {'Target':>6} {'ValidUniq':>9} {'Elig4K':>7} {'<4K':>5} {'Remaining':>9}")
    print("-" * 92)
    tot_v = tot_e = tot_b = tot_r = 0
    for r in rows:
        tot_v += r["validated_unique"]
        tot_e += r["campaign_eligible"]
        tot_b += r["below_4k"]
        tot_r += r["remaining"]
        print(
            f"{r['domain']:<30} {r['target']:>6} {r['validated_unique']:>9} "
            f"{r['campaign_eligible']:>7} {r['below_4k']:>5} {r['remaining']:>9}"
        )
    print("-" * 92)
    print(f"{'TOTAL':<30} {500:>6} {tot_v:>9} {tot_e:>7} {tot_b:>5} {tot_r:>9}")
    if stats:
        print(f"Batch stats: {stats}")
    if quota_dict:
        print(
            f"Quota: used={quota_dict.get('total_units_used', 0)}/{quota_dict.get('budget_limit', 0)} "
            f"(run={quota_dict.get('run_units_used', 0)}, remaining={quota_dict.get('estimated_remaining', 0)}, "
            f"errors={quota_dict.get('error_count', 0)})"
        )
    print("=" * 92)


def run_phase3(
    domains: list[str] | None = None,
    target_per_domain: int = 50,
    max_quota_units: int = 9_200,
    max_queries_per_domain: int = 6,
    max_results_per_query: int = 50,
    reconcile_only: bool = False,
    min_subscribers: int = DEFAULT_MIN_SUBSCRIBERS,
) -> dict[str, Any]:
    registry: dict[str, dict[str, Any]] = exp._load_json(exp.REGISTRY_PATH, {})
    placements: dict[str, list[str]] = exp._load_json(exp.PLACEMENTS_PATH, {d: [] for d in PRIORITY_ORDER})
    query_cache: dict[str, list[str]] = exp._load_json(exp.CACHE_PATH, {})
    checkpoint: dict[str, Any] = exp._load_json(
        exp.CHECKPOINT_PATH,
        {"completed_queries": [], "failed_queries": [], "domain_stats": {}, "quota": {"total_units_used": 0}},
    )

    rec_info = reconcile_primary_domains(registry, placements)
    primary_placements = rec_info["primary_placements"]
    exp._save_json(exp.REGISTRY_PATH, registry)
    exp._save_json(exp.PLACEMENTS_PATH, primary_placements)

    rows_start = build_phase3_table(registry, primary_placements, target=target_per_domain)
    print_phase3_table(
        rows_start,
        f"PHASE 3 STARTING BASELINE (unique={rec_info['unique_validated_total']}, cross_domain_reconciled={len(rec_info['reassigned_cross_domain'])})",
        quota_dict=checkpoint.get("quota"),
    )
    if rec_info["reassigned_cross_domain"]:
        print("Cross-domain records assigned to single primary domain:")
        for item in rec_info["reassigned_cross_domain"]:
            print(f"  - {item['creator_name']} ({item['channel_id']}): primary='{item['primary_domain']}', secondary={item['secondary_domain_tags']}")

    if reconcile_only:
        return {"baseline": rows_start, "reconciled": rec_info}

    dedup, _ = exp.load_baseline_deduplicator(exp.DB_PATH)
    unseen_handles = {normalize_handle(r.get("username")) for r in registry.values() if r.get("username")}
    unseen_urls = {normalize_url(r.get("profile_url")) for r in registry.values() if r.get("profile_url")}
    unseen_names = {normalize_text(r.get("creator_name")) for r in registry.values() if r.get("creator_name")}
    used_primary_cids = {c for cids in primary_placements.values() for c in cids}

    quota = exp.QuotaTracker(
        initial_units=int((checkpoint.get("quota") or {}).get("total_units_used", 0)),
        max_units=max_quota_units,
    )
    provider = exp.QuotaAwareYouTubeProvider(quota=quota)
    completed_set = set(checkpoint.get("completed_queries") or [])
    quota_halted = False
    target_domains = domains if domains else PRIORITY_ORDER

    run_stats = {
        "new_unique_accepted": 0,
        "new_eligible_4k": 0,
        "new_below_4k": 0,
        "existing_excluded": 0,
        "duplicates_rejected": 0,
        "rejected_relevance": 0,
        "rejected_validation": 0,
        "incomplete": 0,
    }

    def _persist() -> None:
        checkpoint["quota"] = quota.to_dict()
        checkpoint["completed_queries"] = sorted(completed_set)
        checkpoint["updated_at"] = _now_iso()
        exp._save_json(exp.REGISTRY_PATH, registry)
        exp._save_json(exp.PLACEMENTS_PATH, primary_placements)
        exp._save_json(exp.CACHE_PATH, query_cache)
        exp._save_json(exp.CHECKPOINT_PATH, checkpoint)

    for dom in target_domains:
        if dom not in exp.DOMAIN_SPECS or quota_halted:
            continue
        spec = exp.DOMAIN_SPECS[dom]
        ds = checkpoint.setdefault("domain_stats", {}).setdefault(
            dom,
            {"existing_excluded": 0, "duplicates_prevented": 0, "rejected_relevance": 0, "rejected_validation": 0, "incomplete": 0},
        )
        cur_cnt = len(set(primary_placements[dom]))
        if cur_cnt >= target_per_domain:
            print(f"\n[SKIP] {dom}: already at {cur_cnt}/{target_per_domain}")
            continue

        all_queries = list(dict.fromkeys(list(spec["queries"]) + EXTRA_QUERIES.get(dom, [])))
        queries_run_here = 0
        camp_input = {
            "campaign_name": f"Phoenix Phase 3 - {dom}",
            "domain": spec["core_domain"],
            "topics": spec["content_keywords"][:12],
            "target_location": "India",
        }
        print(f"\n[DOMAIN] {dom} (start={cur_cnt}/{target_per_domain}, remaining={target_per_domain - cur_cnt})", flush=True)

        for q in all_queries:
            if len(set(primary_placements[dom])) >= target_per_domain or quota_halted or queries_run_here >= max_queries_per_domain:
                break
            q_key = f"{dom}||{q.lower().strip()}"
            if q_key in completed_set and q_key in query_cache:
                continue

            # Search (cache-first)
            if q_key in query_cache:
                cids = query_cache[q_key]
            else:
                try:
                    cids = provider.search_channels(q, max_results=max_results_per_query, region_code="IN")
                    query_cache[q_key] = cids
                except DiscoveryProviderError as exc:
                    msg = f"{q_key}: {exc}"
                    checkpoint.setdefault("failed_queries", []).append({"query": q_key, "error": str(exc), "at": _now_iso()})
                    quota.errors.append(msg)
                    print(f"  [ERROR] {msg}", flush=True)
                    if "HTTP 403" in str(exc) or "HTTP 429" in str(exc) or "quota budget reached" in str(exc).lower():
                        quota_halted = True
                    _persist()
                    break

            queries_run_here += 1
            # Strictly global unique: skip baseline existing AND any creator already in registry/primary_placements
            new_cids: list[str] = []
            for cid in cids:
                if dedup.is_existing({"platform": "YouTube", "channel_id": cid}):
                    ds["existing_excluded"] += 1
                    run_stats["existing_excluded"] += 1
                    continue
                if cid in registry or cid in used_primary_cids:
                    ds["duplicates_prevented"] += 1
                    run_stats["duplicates_rejected"] += 1
                    continue
                new_cids.append(cid)

            if new_cids:
                try:
                    profiles = provider.fetch_channel_profiles(
                        new_cids, discovery_query=q, domain_hint=spec["core_domain"], recent_video_limit=10
                    )
                except DiscoveryProviderError as exc:
                    msg = f"{q_key} (profiles): {exc}"
                    checkpoint.setdefault("failed_queries", []).append({"query": q_key, "error": str(exc), "at": _now_iso()})
                    quota.errors.append(msg)
                    print(f"  [ERROR] {msg}", flush=True)
                    if "HTTP 403" in str(exc) or "HTTP 429" in str(exc) or "quota budget reached" in str(exc).lower():
                        quota_halted = True
                    _persist()
                    break

                # Prioritize >=4K subscribers first when selecting up to target (still retaining genuinely relevant <4K!)
                profiles.sort(key=lambda p: (0 if (p.get("subscribers") or 0) >= min_subscribers else 1, -(p.get("subscribers") or 0)))

                for prof in profiles:
                    if len(set(primary_placements[dom])) >= target_per_domain:
                        break
                    cid = prof["channel_id"]
                    if dedup.is_existing(prof):
                        ds["existing_excluded"] += 1
                        run_stats["existing_excluded"] += 1
                        continue
                    h_norm = normalize_handle(prof.get("username"))
                    u_norm = normalize_url(prof.get("profile_url"))
                    n_norm = normalize_text(prof.get("creator_name"))
                    if cid in registry or cid in used_primary_cids or (h_norm and h_norm in unseen_handles) or (u_norm and u_norm in unseen_urls) or (n_norm and n_norm in unseen_names):
                        ds["duplicates_prevented"] += 1
                        run_stats["duplicates_rejected"] += 1
                        continue

                    rel_ok, rel_meta = exp.verify_video_content_relevance(prof, dom)
                    if not rel_ok:
                        ds["rejected_relevance"] += 1
                        run_stats["rejected_relevance"] += 1
                        continue

                    evaluated = validate_and_predict_creator(prof, camp_input, min_subscribers=min_subscribers)
                    if evaluated["validation_status"] == "rejected":
                        ds["rejected_validation"] += 1
                        run_stats["rejected_validation"] += 1
                        continue
                    if evaluated["validation_status"] == "incomplete":
                        ds["incomplete"] += 1
                        run_stats["incomplete"] += 1

                    ranked = score_and_rank_creators([evaluated], min_relevance=0.0)[0]
                    ranked["identity_key"] = compute_identity_key(ranked)
                    ranked["primary_domain"] = dom
                    ranked["domain_tags"] = [dom]
                    ranked["secondary_domain_tags"] = []
                    ranked["domain_relevance_evidence"] = {dom: rel_meta}
                    ranked["discovered_at"] = _now_iso()
                    ranked["data_breakdown"]["externally_observed_public_metrics"]["observed_recent_likes_sum"] = prof.get("observed_recent_likes_sum")
                    ranked["data_breakdown"]["externally_observed_public_metrics"]["observed_recent_comments_sum"] = prof.get("observed_recent_comments_sum")

                    registry[cid] = ranked
                    primary_placements[dom].append(cid)
                    used_primary_cids.add(cid)
                    if h_norm:
                        unseen_handles.add(h_norm)
                    if u_norm:
                        unseen_urls.add(u_norm)
                    if n_norm:
                        unseen_names.add(n_norm)

                    run_stats["new_unique_accepted"] += 1
                    if ranked.get("eligible_for_recommendations"):
                        run_stats["new_eligible_4k"] += 1
                    elif ranked.get("below_minimum_audience_threshold"):
                        run_stats["new_below_4k"] += 1

            completed_set.add(q_key)
            _persist()
            print(
                f"  q='{q}' -> {len(set(primary_placements[dom]))}/{target_per_domain} "
                f"| total_unique_placed={len(used_primary_cids)} | quota={quota.used_units}/{quota.max_units}",
                flush=True,
            )

        if quota_halted:
            print("[HALT] Stopped cleanly due to quota limit. Checkpointed for resume.", flush=True)
            break

    synced = exp.sync_to_sqlite(registry, exp.DB_PATH)
    print(f"\n[SQLITE] Synced {synced} canonical unseen creators into discovered_creators.", flush=True)

    rows_end = build_phase3_table(registry, primary_placements, target=target_per_domain)
    report = {
        "generated_at": _now_iso(),
        "target_per_domain": target_per_domain,
        "total_target_unique": target_per_domain * len(PRIORITY_ORDER),
        "global_unique_registry_total": len(registry),
        "global_unique_validated_placed": sum(r["validated_unique"] for r in rows_end),
        "domains": rows_end,
        "run_stats": run_stats,
        "quota": quota.to_dict(),
        "quota_halted": quota_halted,
        "failed_queries": checkpoint.get("failed_queries") or [],
    }
    exp._save_json(exp.DISCOVERY_DIR / "phase3_report.json", report)
    print_phase3_table(rows_end, "PHASE 3 PROGRESS REPORT (UNIQUE PRIMARY-DOMAIN COUNTS)", quota.to_dict(), run_stats)
    return report


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE_DIR / ".env")
    except Exception:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--reconcile-only", action="store_true")
    parser.add_argument("--domain", action="append")
    parser.add_argument("--target", type=int, default=50)
    parser.add_argument("--max-quota", type=int, default=9_200)
    parser.add_argument("--max-queries", type=int, default=6)
    parser.add_argument("--max-results", type=int, default=50)
    args = parser.parse_args()
    run_phase3(
        domains=args.domain,
        target_per_domain=args.target,
        max_quota_units=args.max_quota,
        max_queries_per_domain=args.max_queries,
        max_results_per_query=args.max_results,
        reconcile_only=args.reconcile_only,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
