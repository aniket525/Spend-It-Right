import json
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))

from llm_provider import LLMProviderError, MockLLMProvider, create_provider
from orchestrator_agent import CampaignOrchestrator
from planner_tools import PlannerToolkit, verify_numerical_integrity
from rate_card import get_rate_card_price
from schemas import validate_campaign_brief_dict


def check_planner_constraints(plan: dict) -> list[str]:
    errs = []
    allocs = plan["selected_creators"]
    budget = plan["total_budget"]
    spent = plan["total_expenditure"]
    if spent > budget + 1e-6:
        errs.append(f"Budget overspent: {spent} > {budget}")
    if len(allocs) < 4:
        errs.append(f"Fewer than 4 creators: {len(allocs)}")
    if sum(1 for a in allocs if a["subscribers"] >= 1_000_000) > 2:
        errs.append("More than 2 creators >= 1M subscribers")
    for a in allocs:
        if not (1 <= a["posts_bought"] <= 3):
            errs.append(f"Invalid posts_bought={a['posts_bought']}")
        if a["total_cost"] > 0.35 * budget + 1e-6:
            errs.append(f"35% cap violated: {a['total_cost']}")
        _, expected_p = get_rate_card_price(a["subscribers"])
        if a["price_per_post"] != expected_p:
            errs.append(f"Rate card mismatch for {a['creator_name']}")
    return errs


def main():
    toolkit = PlannerToolkit()
    results = []

    def record(name: str, passed: bool, detail: str):
        results.append({"test": name, "passed": bool(passed), "detail": detail})
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}: {detail}")

    # 1. Valid NL request + 6. Valid JSON extraction + 8. Planner tool + 9. Plan generation + 15. Constraints
    orch = CampaignOrchestrator(toolkit=toolkit)
    r1 = orch.handle_request("Launch awareness campaign for a budget gaming headset in gaming and technology with a budget of ₹10 lakh, avoid gambling.")
    c_errs = check_planner_constraints(r1["plan"]) if r1.get("status") == "planned" else ["Not planned"]
    record("01_valid_nl_request", r1["status"] == "planned", f"status={r1['status']}")
    record("06_valid_json_extraction", r1["brief"]["budget"] == 1_000_000.0 and "gaming" in r1["brief"]["topics"], f"budget={r1['brief']['budget']}, topics={r1['brief']['topics']}")
    record("08_planner_tool_invocation", r1["plan"]["feasible"] and len(r1["plan"]["selected_creators"]) >= 4, f"selected={len(r1['plan']['selected_creators'])}")
    record("09_plan_generation_and_usage", r1["usage"]["total_tokens"] > 0 and r1["usage"]["planner_time_ms"] > 0, f"tokens={r1['usage']['total_tokens']}, planner_ms={r1['usage']['planner_time_ms']}")
    record("15_planner_constraint_validation", len(c_errs) == 0, f"errors={c_errs}")

    # 2. Missing budget
    r2 = CampaignOrchestrator(toolkit=toolkit).handle_request("Launch awareness campaign for a gaming headset in gaming and technology.")
    record("02_missing_budget", r2["status"] == "clarification_needed" and "budget" in r2["validation"]["missing_fields"], r2["response"])

    # 3. Invalid budget
    r3 = CampaignOrchestrator(toolkit=toolkit).handle_request("Launch awareness campaign in gaming with budget -5000.")
    record("03_invalid_budget", r3["status"] == "clarification_needed" and len(r3["validation"]["invalid_fields"]) > 0, r3["response"])

    # 4. Missing campaign objective
    r4 = CampaignOrchestrator(toolkit=toolkit).handle_request("Gaming and technology creators with budget ₹10 lakh.")
    record("04_missing_objective", r4["status"] == "clarification_needed" and "campaign_objective" in r4["validation"]["missing_fields"], r4["response"])

    # 5. Ambiguous request
    r5 = CampaignOrchestrator(toolkit=toolkit).handle_request("Do something unclear soon.")
    record("05_ambiguous_request", r5["status"] == "clarification_needed", r5["response"])

    # 7. Invalid structured output
    bad_prov = MockLLMProvider(simulate_invalid_json=True)
    orch_bad = CampaignOrchestrator(provider=bad_prov, toolkit=toolkit)
    try:
        orch_bad.handle_request("Launch gaming campaign with ₹10 lakh.")
        record("07_invalid_structured_output", False, "Did not raise LLMProviderError")
    except LLMProviderError as exc:
        record("07_invalid_structured_output", True, str(exc))

    # 10. Agent disagreement explanation
    synthetic_conflict_plan = dict(r1["plan"])
    synthetic_conflict_plan["selected_creators"] = [dict(r1["plan"]["selected_creators"][0])]
    synthetic_conflict_plan["selected_creators"][0]["trust_score"] = 45.0
    synthetic_conflict_plan["selected_creators"][0]["anomalies"] = ["Sudden 2-week view spike"]
    ev = toolkit.get_creator_evidence(synthetic_conflict_plan, synthetic_conflict_plan["selected_creators"][0]["creator_name"])
    record("10_agent_disagreement_explanation", len(ev.get("conflict_explanation", [])) > 0, "; ".join(ev.get("conflict_explanation", [])))

    # 11. Follow-up budget modification (₹12 lakh)
    r11 = orch.handle_request("Increase the budget to ₹12 lakh.")
    c_errs_11 = check_planner_constraints(r11["plan"])
    record("11_followup_budget_modification", r11["status"] == "revised" and r11["brief"]["budget"] == 1_200_000.0 and len(c_errs_11) == 0,
           f"new_budget={r11['brief']['budget']}, spent={r11['plan']['total_expenditure']}")

    # 12. Creator replacement request
    target_creator = r11["plan"]["selected_creators"][-1]["creator_name"]
    r12 = orch.handle_request(f"Replace {target_creator} with another suitable candidate.")
    new_names = [a["creator_name"] for a in r12["plan"]["selected_creators"]]
    record("12_creator_replacement_request", r12["status"] == "revised" and target_creator not in new_names,
           f"replaced={target_creator}, removed={r12['comparison']['removed_creators']}, added={r12['comparison']['added_creators']}")

    # 13. Comparison between two plans
    r13 = orch.handle_request("Compare the current plan with a plan without Trend Scout.")
    record("13_plan_comparison", r13["status"] == "compared" and "expenditure_delta" in r13["comparison"],
           f"delta_inr={r13['comparison']['expenditure_delta']}")

    # 14. Numerical hallucination prevention
    bad_text = "We will spend INR 999,999,999 and results are guaranteed!"
    integ_bad = verify_numerical_integrity(bad_text, r1["plan"])
    integ_good = verify_numerical_integrity(r1["response"], r1["plan"])
    record("14_numerical_hallucination_prevention", (not integ_bad["passed"]) and integ_good["passed"],
           f"caught_issues={integ_bad['issues']}")

    # 16. LLM API failure
    fail_prov = MockLLMProvider(simulate_failure=True)
    orch_fail = CampaignOrchestrator(provider=fail_prov, toolkit=toolkit)
    try:
        orch_fail.handle_request("Launch gaming campaign with ₹10 lakh.")
        record("16_llm_api_failure", False, "Did not raise LLMProviderError")
    except LLMProviderError as exc:
        record("16_llm_api_failure", True, str(exc))

    # 17. Invalid or unavailable model & missing live credentials
    bad_model_ok = False
    try:
        create_provider("mock", "nonexistent-model")
    except LLMProviderError:
        bad_model_ok = True
    no_key_ok = False
    try:
        create_provider("openai_compatible", "gpt-4o-mini")
    except LLMProviderError:
        no_key_ok = True
    record("17_invalid_model_and_missing_creds", bad_model_ok and no_key_ok, f"bad_model_rejected={bad_model_ok}, missing_key_rejected={no_key_ok}")

    # 18. Reproducible mock-provider tests
    orch_a = CampaignOrchestrator(toolkit=toolkit)
    orch_b = CampaignOrchestrator(toolkit=toolkit)
    ra = orch_a.handle_request("Launch awareness campaign for a budget gaming headset in gaming and technology with a budget of ₹10 lakh.")
    rb = orch_b.handle_request("Launch awareness campaign for a budget gaming headset in gaming and technology with a budget of ₹10 lakh.")
    repro = (
        [a["channel_id"] for a in ra["plan"]["selected_creators"]] == [b["channel_id"] for b in rb["plan"]["selected_creators"]]
        and ra["usage"]["total_tokens"] == rb["usage"]["total_tokens"]
    )
    record("18_reproducible_mock_provider", repro, f"tokens={ra['usage']['total_tokens']}")

    out_path = BASE_DIR / "reports" / "orchestrator" / "orchestrator_test_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    passed_cnt = sum(1 for r in results if r["passed"])
    print(f"\nSUMMARY: {passed_cnt}/{len(results)} tests passed. Saved {out_path}")
    if passed_cnt != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
