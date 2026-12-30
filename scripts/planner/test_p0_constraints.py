"""Permanent regression tests for P0-3: max_creators, max_posts_per_creator, and min_trust_score enforcement."""
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from planner_agent import PlannerAgent
from planner_tools import PlannerToolkit


def main():
    creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    videos = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    planner = PlannerAgent(use_v2_router=True)
    toolkit = PlannerToolkit(creators_df=creators, videos_df=videos, planner=planner)

    base_brief = {
        "campaign_name": "P0-3 Limit Enforcement Test",
        "campaign_objective": "Product Launch Awareness",
        "campaign_brief": "Gaming and tech launch",
        "domain": "Gaming",
        "topics": ["gaming", "technology", "review"],
        "budget": 1_000_000.0,
        "avoid": ["gambling"],
    }

    tests = []

    def check(name: str, ok: bool, detail: str):
        tests.append((name, bool(ok), detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    # 1. max_creators=5 and max_posts_per_creator=2 enforced end-to-end
    b1 = dict(base_brief, additional_requirements={"max_creators": 5, "max_posts_per_creator": 2})
    p1 = toolkit.generate_campaign_plan(b1, prediction_date="2026-10-01T00:00:00Z")
    sel1 = p1["selected_creators"]
    max_p1 = max(int(a["posts_bought"]) for a in sel1)
    al1 = p1["applied_limits"]
    check(
        "01_max_creators_5_and_max_posts_2",
        p1["feasible"] and len(sel1) <= 5 and max_p1 <= 2 and al1["max_creators"] == 5 and al1["max_posts_per_creator"] == 2,
        f"selected={len(sel1)}, max_posts={max_p1}, applied_limits={al1}",
    )

    # 2. min_trust_score=85 excludes EVERY creator < 85:
    #    (a) Controlled fixture: Creator A (trust=39.3) MUST be excluded; Creator B (trust=88.1) remains eligible.
    #    (b) Real dataset: zero selected creators may violate trust_score < 85.0.
    b2 = dict(base_brief, additional_requirements={"min_trust_score": 85.0})
    p2 = toolkit.generate_campaign_plan(b2, prediction_date="2026-10-01T00:00:00Z")
    violations = [(a["creator_name"], a["trust_score"]) for a in p2["selected_creators"] if float(a["trust_score"]) < 85.0]

    # Controlled fixture using real PlannerAgent P0 pre-MILP enforcement
    orig_audit = planner.auditor_agent.audit
    fixture_scores = {}

    def _fixture_audit(creator_info, post_history, campaign_brief, prediction_date):
        res = orig_audit(creator_info, post_history, campaign_brief, prediction_date)
        cname = str(creator_info.get("creator_name", ""))
        if cname in fixture_scores:
            res = dict(res)
            ta = dict(res["trust_assessment"])
            ta["trust_score"] = fixture_scores[cname]
            res["trust_assessment"] = ta
        return res

    # Pick two eligible Gaming/Tech creators deterministically for the controlled fixture
    base_names = [a["creator_name"] for a in p2["selected_creators"][:2]]
    creator_a_name, creator_b_name = base_names[0], base_names[1]
    fixture_scores[creator_a_name] = 39.3
    fixture_scores[creator_b_name] = 88.1
    try:
        planner.auditor_agent.audit = _fixture_audit
        p2_fix = toolkit.generate_campaign_plan(b2, prediction_date="2026-10-01T00:00:00Z")
    finally:
        planner.auditor_agent.audit = orig_audit

    fix_selected_names = [a["creator_name"] for a in p2_fix["selected_creators"]]
    fix_violations = [(a["creator_name"], a["trust_score"]) for a in p2_fix["selected_creators"] if float(a["trust_score"]) < 85.0]
    a_excluded = creator_a_name not in fix_selected_names
    b_eligible = (creator_b_name in fix_selected_names) or any(
        c.get("creator_name") == creator_b_name for c in p2_fix.get("strongest_rejected_candidates", [])
    )
    check(
        "02_min_trust_85_excludes_fixture_39_3_allows_88_1_and_no_violations",
        p2["feasible"]
        and len(violations) == 0
        and p2_fix["feasible"]
        and a_excluded
        and b_eligible
        and len(fix_violations) == 0
        and p2["applied_limits"]["effective_min_trust_score"] == 85.0,
        f"real_selected={len(p2['selected_creators'])}, real_violations={violations}, fixture_A({creator_a_name}=39.3)_excluded={a_excluded}, fixture_B({creator_b_name}=88.1)_eligible={b_eligible}, fix_violations={fix_violations}",
    )

    # 3. Over-strict min_trust_score=99 explains infeasibility due to trust filtering
    b3 = dict(base_brief, additional_requirements={"min_trust_score": 99.0})
    p3 = toolkit.generate_campaign_plan(b3, prediction_date="2026-10-01T00:00:00Z")
    check(
        "03_strict_trust_99_infeasible_with_clear_reason",
        (not p3["feasible"]) and ("trust_score" in p3["status_reason"] or "eligible candidates" in p3["status_reason"]),
        f"feasible={p3['feasible']}, reason={p3['status_reason']}",
    )

    # 4. Invalid parameter values rejected strictly with ValueError
    invalid_cases = [
        ("max_creators=2 (<4)", {"max_creators": 2}),
        ("max_creators=True (bool)", {"max_creators": True}),
        ("max_posts_per_creator=0", {"max_posts_per_creator": 0}),
        ("max_posts_per_creator=4 (>3)", {"max_posts_per_creator": 4}),
        ("min_trust_score=-5", {"min_trust_score": -5}),
        ("min_trust_score=105", {"min_trust_score": 105}),
        ("min_trust_score='abc'", {"min_trust_score": "abc"}),
    ]
    bad_ok = []
    for label, req in invalid_cases:
        try:
            toolkit.generate_campaign_plan(dict(base_brief, additional_requirements=req), prediction_date="2026-10-01T00:00:00Z")
            bad_ok.append((label, False))
        except ValueError:
            bad_ok.append((label, True))
    all_bad_rejected = all(ok for _, ok in bad_ok)
    check("04_invalid_limit_parameters_rejected", all_bad_rejected, str(bad_ok))

    # 5. summary_metrics mirrors applied_limits (persisted into API response / SQLite)
    check(
        "05_applied_limits_exposed_in_summary_metrics",
        p1["summary_metrics"].get("applied_limits") == p1["applied_limits"],
        f"summary_applied={p1['summary_metrics'].get('applied_limits')}",
    )

    passed = sum(1 for _, ok, _ in tests if ok)
    print(f"\nSUMMARY: {passed}/{len(tests)} P0-3 parameter enforcement tests passed.")
    if passed != len(tests):
        sys.exit(1)


if __name__ == "__main__":
    main()
