"""Comprehensive Live E2E Validation of Unseen Creator Discovery System (5 Scenarios).

Uses real YouTube Data API v3 (capped to 2 queries/scenario x 3 results to be quota-conscious)
+ real FastAPI TestClient + isolated temporary SQLite DB (never mutates user's DB or master CSVs).
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from dotenv import load_dotenv
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "scripts"))

temp_db = tempfile.mktemp(suffix=".db").replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite:///{temp_db}"
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient
from backend.main import app
from backend.database import Base, engine
from discovery.providers import YouTubeDataAPIProvider, DiscoveryProviderError
from discovery.deduplicator import normalize_text, normalize_handle

SCENARIOS = [
    ("A_AI_Smartphone_Launch", {"campaign_name": "AI Smartphone Launch", "domain": "Technology", "subdomain": "smartphones", "topics": ["ai", "smartphone"], "target_location": "India"}),
    ("B_Underwater_Photography", {"campaign_name": "Underwater Photography", "domain": "Travel", "subdomain": "underwater photography", "topics": ["underwater", "photography"], "target_location": "India"}),
    ("C_Organic_Skincare", {"campaign_name": "Organic Skincare", "domain": "Beauty", "subdomain": "organic skincare", "topics": ["organic", "skincare"], "target_location": "India"}),
    ("D_Personal_Finance_Education", {"campaign_name": "Personal Finance Education", "domain": "Finance", "subdomain": "personal finance", "topics": ["personal finance", "investing"], "target_location": "India"}),
    ("E_Fitness_and_Nutrition", {"campaign_name": "Fitness and Nutrition", "domain": "Fitness", "subdomain": "nutrition", "topics": ["fitness", "nutrition"], "target_location": "India"}),
]


def main():
    Base.metadata.create_all(bind=engine)
    master = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    master_cids = set(master["channel_id"].astype(str).str.strip().str.lower())
    master_handles = {normalize_handle(h) for h in master.get("handle", pd.Series([], dtype=str)).dropna() if normalize_handle(h)}
    master_names = {normalize_text(n) for n in master["creator_name"].dropna()}

    client = TestClient(app)
    tok = client.post("/api/auth/demo-evaluator").json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    report = {"scenarios": {}, "idempotency": {}, "degradation": {}, "legacy_flag_off": {}}

    for label, sc in SCENARIOS:
        body = dict(sc, include_external=True, refresh=False, persist=True, max_external_per_query=3, min_relevance=0.25)
        r = client.post("/api/discovery/search", json=body, headers=headers)
        assert r.status_code == 200, f"{label} search failed: {r.status_code} {r.text}"
        data = r.json()

        # Verify every 'unseen' creator is genuinely absent from master_creators.csv!
        unseen_list = [c for c in data["creators"] if c["classification"] == "unseen"]
        false_unseen = []
        for u in unseen_list:
            cid_l = str(u.get("channel_id") or "").strip().lower()
            h_l = normalize_handle(u.get("username") or "")
            n_l = normalize_text(u.get("creator_name") or "")
            if (cid_l and cid_l in master_cids) or (h_l and h_l in master_handles) or (n_l and n_l in master_names):
                false_unseen.append(u["creator_name"])

        # Budget-aware plan (reuses cache — 0 extra search.list quota!)
        bp = client.post("/api/discovery/budget-plan", json={
            "domain": sc["domain"],
            "topics": sc["topics"],
            "budget_inr": 1_000_000,
            "min_creators": 4,
            "target_posts": 12,
            "max_posts_per_creator": 3,
            "include_external": False,
        }, headers=headers).json()

        # Also combine existing + unseen directly via engine budget plan (using search results)
        from backend.routers.discovery_router import _get_engine
        comb_bp = _get_engine().build_budget_aware_plan(data["creators"], budget_inr=1_000_000, min_creators=4, target_posts=12, max_posts_per_creator=3)

        conf_dist = {}
        for c in data["creators"]:
            conf_dist[c["prediction_confidence"]] = conf_dist.get(c["prediction_confidence"], 0) + 1

        rec = {
            "queries": data["queries"],
            "provider_status": data["provider_status"],
            "provider_error": data["provider_error"],
            "cache_hit": data["cache_hit"],
            "summary": data["summary"],
            "unseen_verified_absent_from_master": len(false_unseen) == 0,
            "false_unseen_collisions": false_unseen,
            "sample_unseen": [
                {
                    "name": u["creator_name"],
                    "channel_id": u["channel_id"],
                    "subs": u["subscribers"],
                    "avg_views": round(u["avg_views"]) if u["avg_views"] is not None else None,
                    "er_pct": u["engagement_rate_pct"],
                    "conf": u["prediction_confidence"],
                    "trust": u["trust_status"],
                    "rank": u["unified_rank_score"],
                }
                for u in unseen_list[:5]
            ],
            "confidence_distribution": conf_dist,
            "combined_budget_plan": {
                "feasible": comb_bp["feasible"],
                "estimated_budget_inr": comb_bp["total_estimated_cost_inr"],
                "allocated_posts": comb_bp["allocated_posts"],
                "target_posts": comb_bp["target_posts"],
                "existing_selected": comb_bp.get("existing_creators_count", 0),
                "unseen_selected": comb_bp.get("unseen_creators_count", 0),
                "warnings": comb_bp.get("warnings", []),
            },
        }
        report["scenarios"][label] = rec
        print(f"\n=== {label} ===")
        print(f"  status={rec['provider_status']} | existing={rec['summary']['existing_discovered']} | unseen={rec['summary']['unseen_discovered']} | relevant={rec['summary']['total_relevant']} | rejected={rec['summary']['rejected_count']} | dups={rec['summary']['duplicates_removed']} | unseen_absent_OK={rec['unseen_verified_absent_from_master']}")
        print(f"  conf={conf_dist} | bplan: feas={comb_bp['feasible']} spent=INR {comb_bp['total_estimated_cost_inr']:,.0f} posts={comb_bp['allocated_posts']}/12 (ex={comb_bp.get('existing_creators_count',0)}, un={comb_bp.get('unseen_creators_count',0)})")
        for u in rec["sample_unseen"][:3]:
            print(f"    UNSEEN: {u['name']} ({u['channel_id']}) subs={u['subs']} avg_v={u['avg_views']} er={u['er_pct']} conf={u['conf']} rank={u['rank']}")

    # 5. Repeat Scenario A to confirm cache hit + DB idempotency (zero new search.list quota!)
    db_before = client.get("/api/discovery/creators?page_size=100", headers=headers).json()["total"]
    r_dup = client.post("/api/discovery/search", json=dict(SCENARIOS[0][1], include_external=True, refresh=False, persist=True, max_external_per_query=3), headers=headers).json()
    db_after = client.get("/api/discovery/creators?page_size=100", headers=headers).json()["total"]
    report["idempotency"] = {"cache_hit": r_dup["cache_hit"], "db_total_before": db_before, "db_total_after": db_after, "no_duplicates_added": db_before == db_after}
    print(f"\n=== IDEMPOTENCY & CACHE ===")
    print(json.dumps(report["idempotency"]))

    # 6. Graceful degradation when external API key is invalid
    bad_prov = YouTubeDataAPIProvider(api_key="", timeout_sec=3.0)
    try:
        bad_prov.discover(["test"])
        report["degradation"] = {"ok": False}
    except DiscoveryProviderError as exc:
        report["degradation"] = {"ok": True, "message": str(exc)}
    print(f"\n=== GRACEFUL DEGRADATION ===\n  {report['degradation']}")

    # 7. Legacy campaign planning unchanged with UNSEEN_DISCOVERY_ENABLED=false
    from backend.config import UNSEEN_DISCOVERY_ENABLED
    cr = client.post("/api/campaigns", json={"campaign_name": "Legacy Check", "domain": "Gaming", "objective": "Brand Awareness", "topics": ["gaming", "technology"], "avoid": ["gambling"], "budget_inr": 1000000, "max_posts_per_creator": 3, "duration_days": 28, "platform": "YouTube"}, headers=headers)
    pl = client.post(f"/api/campaigns/{cr.json()['id']}/generate-plan", json={}, headers=headers).json()["plan"]
    report["legacy_flag_off"] = {
        "flag_default_off": not UNSEEN_DISCOVERY_ENABLED,
        "create_status": cr.status_code,
        "feasible": pl["feasible"],
        "selected": len(pl["selected_creators"]),
        "spent_inr": pl["total_expenditure"],
    }
    print(f"\n=== LEGACY WORKFLOW (FLAG OFF) ===\n  {report['legacy_flag_off']}")

    out_path = BASE_DIR / "reports" / "discovery_e2e_5scenarios.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()
