"""Phase 4/5: Read-only Cohort-Scoped Final Integration, Usability, Safety & Performance Audit.

Verifies without modifying any dataset, model, feature flag, or SQLite record.
Explicitly distinguishes three SQLite `unseen` cohorts:
  1. Project Phoenix Placed (500): 50 distinct canonical channels x 10 compound domains.
  2. Project Phoenix Unplaced Preserved (7): Phase 1 records kept safely without domain assignment.
  3. Legacy Pre-Phoenix E2E (15): earlier single-scenario Technology E2E rows (preserved, not deleted).
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.config import MIN_CREATOR_SUBSCRIBERS, UNSEEN_DISCOVERY_ENABLED
from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.expand_unseen_creators import DOMAIN_SPECS
from scripts.discovery.providers import InternalDatasetProvider

PHOENIX_DOMAINS = set(DOMAIN_SPECS.keys())


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    print("=" * 80)
    print("1. DATABASE & REGISTRY COHORT-SCOPED INTEGRITY")
    print("=" * 80)
    master_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    master_cids = set(master_df["channel_id"].astype(str).str.strip())
    reg = json.loads((BASE_DIR / "data" / "discovery" / "unseen_creators_registry.json").read_text(encoding="utf-8"))
    pl = json.loads((BASE_DIR / "data" / "discovery" / "domain_placements.json").read_text(encoding="utf-8"))
    placed_set = {c for v in pl.values() for c in v}
    unplaced_set = set(reg.keys()) - placed_set

    t0 = time.perf_counter()
    con = sqlite3.connect(str(BASE_DIR / "database" / "spend_it_right.db"))
    cur = con.cursor()
    cur.execute("SELECT COUNT(*) FROM discovered_creators")
    sql_total = cur.fetchone()[0]
    cur.execute("SELECT classification, COUNT(*) FROM discovered_creators GROUP BY classification")
    by_class = dict(cur.fetchall())
    cur.execute(
        "SELECT channel_id, domain, subscribers, avg_views, engagement_rate_pct, validation_status, flags_json "
        "FROM discovered_creators WHERE classification='unseen'"
    )
    unseen_rows = cur.fetchall()
    sql_ms = (time.perf_counter() - t0) * 1000.0
    con.close()

    cohort_placed = [r for r in unseen_rows if r[0] in placed_set]
    cohort_unplaced = [r for r in unseen_rows if r[0] in unplaced_set]
    cohort_legacy = [r for r in unseen_rows if r[0] not in reg]

    placed_dom_counts: dict[str, int] = {}
    for r in cohort_placed:
        placed_dom_counts[r[1]] = placed_dom_counts.get(r[1], 0) + 1

    placed_b4k = [r for r in cohort_placed if r[2] is not None and r[2] < 4000]
    placed_b4k_flagged = [r for r in placed_b4k if "below_minimum_audience_threshold" in (r[6] or "")]
    placed_er_null = sum(1 for r in cohort_placed if r[4] is None)
    placed_susp = sum(1 for r in cohort_placed if r[5] == "suspicious")

    legacy_b4k = [r for r in cohort_legacy if r[2] is not None and r[2] < 4000]
    legacy_b4k_unflagged = [r for r in legacy_b4k if "below_minimum_audience_threshold" not in (r[6] or "")]

    print(f"  SQLite total={sql_total}, by_class={by_class}, query_time={sql_ms:.2f}ms")
    print(f"  Cohorts: phoenix_placed={len(cohort_placed)}, phoenix_unplaced={len(cohort_unplaced)}, legacy_e2e={len(cohort_legacy)}")
    print(f"  Phoenix placed domains (50 each): {placed_dom_counts}")
    print(f"  Phoenix placed: below_4k={len(placed_b4k)} (flagged={len(placed_b4k_flagged)}), er_null={placed_er_null}, suspicious={placed_susp}")
    print(f"  Legacy E2E: count={len(cohort_legacy)}, domains={set(r[1] for r in cohort_legacy)}, pre_refinement_unflagged_lt4k={len(legacy_b4k_unflagged)}")

    check("cohort_phoenix_500_placed_unique", len(cohort_placed) == 500 and len({r[0] for r in cohort_placed}) == 500)
    check("cohort_phoenix_50_per_domain", set(placed_dom_counts.keys()) == PHOENIX_DOMAINS and all(v == 50 for v in placed_dom_counts.values()))
    check("cohort_phoenix_7_unplaced_preserved", len(cohort_unplaced) == 7 and len(reg) == 507)
    check("cohort_legacy_15_preserved_isolated", len(cohort_legacy) == 15 and set(r[1] for r in cohort_legacy) == {"Technology"})
    check("cohort_zero_overlap_with_master_all_unseen", len({r[0] for r in unseen_rows} & master_cids) == 0)
    check("cohort_phoenix_all_below4k_flagged", len(placed_b4k) == 249 and len(placed_b4k_flagged) == 249, f"{len(placed_b4k_flagged)}/{len(placed_b4k)}")
    check("cohort_phoenix_missing_er_null_preserved", placed_er_null == 15, f"er_null={placed_er_null}")
    check("cohort_legacy_unflagged_lt4k_accounted", len(legacy_b4k_unflagged) == 10, f"unflagged_legacy_lt4k={len(legacy_b4k_unflagged)}")
    check("db_query_fast_under_100ms", sql_ms < 100.0, f"{sql_ms:.2f}ms")
    check("feature_flag_default_off", UNSEEN_DISCOVERY_ENABLED is False, f"UNSEEN_DISCOVERY_ENABLED={UNSEEN_DISCOVERY_ENABLED}")
    check("min_subscribers_default_4000", MIN_CREATOR_SUBSCRIBERS == 4000, f"MIN_CREATOR_SUBSCRIBERS={MIN_CREATOR_SUBSCRIBERS}")

    print("\n" + "=" * 80)
    print("2. CAMPAIGN RECOMMENDATION SAFETY (ALL 500 PLACED CREATORS)")
    print("=" * 80)
    engine = UnseenCreatorDiscoveryEngine(
        internal_provider=InternalDatasetProvider(master_df, pd.DataFrame(columns=["channel_id", "views", "likes", "comments", "published_at", "title"]))
    )
    placed_records = [reg[c] for v in pl.values() for c in v]
    plan = engine.build_budget_aware_plan(
        placed_records,
        budget_inr=2_000_000,
        min_creators=10,
        target_posts=30,
        max_posts_per_creator=3,
        allow_below_min=False,
    )
    sel = plan["selected_creators"]
    check("safety_plan_within_budget", plan["total_estimated_cost_inr"] <= 2_000_000.0, f"spent=INR {plan['total_estimated_cost_inr']:,.0f}")
    check("safety_zero_below4k_selected", sum(1 for c in sel if (c.get("subscribers") or 0) < 4000 or c.get("below_minimum_audience_threshold")) == 0)
    check("safety_zero_suspicious_selected", sum(1 for c in sel if c.get("validation_status") == "suspicious") == 0)
    check("safety_zero_irrelevant_selected", sum(1 for c in sel if max(c.get("domain_relevance_score") or 0, c.get("topic_relevance_score") or 0) < 0.25) == 0)

    print("\n" + "=" * 80)
    print("3. FASTAPI REGISTRY BROWSER API (ZERO YOUTUBE API CALLS)")
    print("=" * 80)
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.auth import get_current_user
    from backend.models import User

    app.dependency_overrides[get_current_user] = lambda: User(id=1, email="audit@example.com", name="Audit", role="user")
    client = TestClient(app)

    t1 = time.perf_counter()
    r_all = client.get("/api/discovery/creators?classification=unseen&page=1&page_size=24")
    dt_all = (time.perf_counter() - t1) * 1000.0
    body_all = r_all.json()
    d_counts = body_all.get("domain_counts") or {}
    check(
        "api_registry_unseen_522_with_domain_counts",
        r_all.status_code == 200 and body_all["total"] == 522 and all(d_counts.get(d) == 50 for d in PHOENIX_DOMAINS),
        f"total={body_all.get('total')}, total_pages={body_all.get('total_pages')}, ms={dt_all:.1f}",
    )

    r_dom = client.get("/api/discovery/creators?classification=unseen&domain=Photography%20%26%20Creativity&page=1&page_size=100")
    check("api_domain_filter_photo_50", r_dom.status_code == 200 and r_dom.json()["total"] == 50, f"total={r_dom.json().get('total')}")

    r_elig = client.get("/api/discovery/creators?classification=unseen&domain=Technology%20%26%20Gadgets&eligibility=eligible&page=1&page_size=100")
    check("api_eligibility_filter_tech_28", r_elig.status_code == 200 and r_elig.json()["total"] == 28 and all((c["subscribers"] or 0) >= 4000 for c in r_elig.json()["creators"]), f"total={r_elig.json().get('total')}")

    r_b4k = client.get("/api/discovery/creators?classification=unseen&domain=Technology%20%26%20Gadgets&eligibility=below_4k&page=1&page_size=100")
    check("api_below4k_filter_tech_22", r_b4k.status_code == 200 and r_b4k.json()["total"] == 22 and all((c["subscribers"] or 0) < 4000 for c in r_b4k.json()["creators"]), f"total={r_b4k.json().get('total')}")

    r_susp = client.get("/api/discovery/creators?classification=unseen&eligibility=suspicious&page=1&page_size=100")
    check("api_suspicious_filter_17", r_susp.status_code == 200 and r_susp.json()["total"] == 17, f"total={r_susp.json().get('total')}")

    r_ext = client.post("/api/discovery/search", json={
        "campaign_name": "Audit Internal Only",
        "domain": "Technology",
        "topics": ["smartphones", "ai"],
        "include_external": False,
        "persist": False,
    })
    check("api_internal_only_search_no_yt_calls", r_ext.status_code == 200 and r_ext.json()["provider"] == "internal_only")

    app.dependency_overrides.clear()

    print("\n" + "=" * 80)
    print(f"PHASE 4/5 AUDIT SUMMARY: {passed}/{total} checks passed")
    print("=" * 80)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
