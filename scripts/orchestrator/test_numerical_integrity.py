"""Permanent regression tests for P0-2 Numerical Integrity Hardening.

Covers:
  - Original 7 P0-2 tests (fabricated views/trust/price/budget/interval + valid values/aggregates)
  - All 7 independent-audit bypasses (written words, alt trust wording, price-as-impressions,
    rule_constants collision, single-digit post count, same-sentence multi-creator trust swap,
    unverified comparison passthrough)
  - Live LLM response validation (actual resp.content validated, NOT draft)
  - Orchestrator path enforcement (compare_no_trend, explain_creator, initial, revised)
  - Fail-closed blocking & safe fallback when LLM persistently hallucinates
  - Retry-recovery path when LLM fixes claim on retry
"""
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from llm_provider import BaseLLMProvider, LLMResponse
from orchestrator_agent import CampaignOrchestrator
from planner_tools import PlannerToolkit, verify_evidence_integrity, verify_numerical_integrity


def make_sample_plan() -> dict:
    return {
        "feasible": True,
        "total_budget": 1_000_000.0,
        "total_expenditure": 984_000.0,
        "remaining_budget": 16_000.0,
        "eligible_candidates_count": 19,
        "applied_limits": {
            "min_creators": 4,
            "max_creators": None,
            "max_posts_per_creator": 3,
            "min_trust_score": None,
            "effective_min_trust_score": 35.0,
            "max_million_plus_creators": 2,
            "max_budget_share_per_creator": 0.35,
        },
        "summary_metrics": {
            "selected_count": 3,
            "total_posts": 4,
            "total_expected_views": 26_242_298.0,
            "total_low_80_views": 8_500_000.0,
            "total_high_80_views": 55_000_000.0,
            "total_objective_value": 19_469_183.5,
        },
        "selected_creators": [
            {
                "creator_name": "Techno Gamerz",
                "channel_id": "UC1",
                "domain": "Gaming",
                "subscribers": 54_400_000,
                "price_per_post": 300_000,
                "posts_bought": 1,
                "total_cost": 300_000,
                "usual_views": 10_000_000.0,
                "expected_views": 11_509_849.0,
                "low_80_views": 3_980_000.0,
                "high_80_views": 24_900_000.0,
                "total_expected_views": 11_509_849.0,
                "total_low_80_views": 3_980_000.0,
                "total_high_80_views": 24_900_000.0,
                "trust_score": 97.15,
                "trust_category": "HIGH_TRUST",
                "trend_boost": 0.91,
                "risk_adjusted_views": 9_627_386.75,
                "utility_per_post": 8_511_163.0,
            },
            {
                "creator_name": "Dhruv Rathee",
                "channel_id": "UC2",
                "domain": "Education",
                "subscribers": 33_500_000,
                "price_per_post": 300_000,
                "posts_bought": 1,
                "total_cost": 300_000,
                "usual_views": 14_000_000.0,
                "expected_views": 14_684_449.0,
                "low_80_views": 4_500_000.0,
                "high_80_views": 30_000_000.0,
                "total_expected_views": 14_684_449.0,
                "total_low_80_views": 4_500_000.0,
                "total_high_80_views": 30_000_000.0,
                "trust_score": 100.0,
                "trust_category": "HIGH_TRUST",
                "trend_boost": 0.90,
                "risk_adjusted_views": 12_138_336.75,
                "utility_per_post": 10_924_503.0,
            },
            {
                "creator_name": "freefincal",
                "channel_id": "UC3",
                "domain": "Finance",
                "subscribers": 179_000,
                "price_per_post": 40_000,
                "posts_bought": 2,
                "total_cost": 80_000,
                "usual_views": 15_000.0,
                "expected_views": 24_000.0,
                "low_80_views": 10_000.0,
                "high_80_views": 50_000.0,
                "trust_score": 86.05,
                "trust_category": "HIGH_TRUST",
                "trend_boost": 0.95,
                "risk_adjusted_views": 20_500.0,
                "utility_per_post": 16_758.75,
            },
        ],
        "strongest_rejected_candidates": [],
    }


def make_previous_plan() -> dict:
    p = make_sample_plan()
    p["total_expenditure"] = 864_000.0
    p["remaining_budget"] = 136_000.0
    p["summary_metrics"] = dict(p["summary_metrics"], total_expected_views=25_742_298.0)
    return p


class ScriptedHallucinatingProvider(BaseLLMProvider):
    """Test double returning scripted text sequences to verify fail-closed & retry logic."""
    provider_name = "scripted_test"

    def __init__(self, json_response: dict, text_sequence: list[str]):
        super().__init__("scripted-test-v1")
        self._json = json_response
        self._texts = list(text_sequence)
        self.text_calls = 0

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return LLMResponse(
            content=json.dumps(self._json), parsed_json=self._json,
            provider=self.provider_name, model=self.model,
            input_tokens=10, output_tokens=10, total_tokens=20, api_cost_usd=0.0, latency_ms=1.0,
        )

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        txt = self._texts[min(self.text_calls, len(self._texts) - 1)]
        self.text_calls += 1
        return LLMResponse(
            content=txt, parsed_json=None,
            provider=self.provider_name, model=self.model,
            input_tokens=10, output_tokens=10, total_tokens=20, api_cost_usd=0.0, latency_ms=1.0,
        )


def main():
    plan = make_sample_plan()
    prev_plan = make_previous_plan()
    tests = []

    def check(name: str, passed: bool, detail: str):
        tests.append((name, bool(passed), detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")

    # --- Original 5 rejection tests ---
    r1 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz will get 999,999,999 views. Not guaranteed. Human approval required.",
        plan,
    )
    check("01_fabricated_expected_views_rejected", not r1["passed"], str(r1["issues"]))

    r2 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz has trust score 100/100. Not guaranteed. Human approval required.",
        plan,
    )
    check("02_entity_bound_fabricated_trust_score_rejected", not r2["passed"], str(r2["issues"]))

    r3 = verify_numerical_integrity(
        "Total spent INR 984,000. freefincal costs INR 555,000/post. Not guaranteed. Human approval required.",
        plan,
    )
    check("03_fabricated_creator_price_rejected", not r3["passed"], str(r3["issues"]))

    r4 = verify_numerical_integrity(
        "Total spent INR 888,000 of INR 1,000,000. Not guaranteed. Human approval required.",
        plan,
    )
    check("04_incorrect_budget_total_rejected", not r4["passed"], str(r4["issues"]))

    r5 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz 80% CI [100 - 999,999,999]. Not guaranteed. Human approval required.",
        plan,
    )
    check("05_incorrect_prediction_interval_rejected", not r5["passed"], str(r5["issues"]))

    # --- All 7 newly discovered bypasses MUST BE REJECTED ---
    b1 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz gets one billion views. Not guaranteed. Human approval required.",
        plan,
    )
    check("06_bypass1_written_out_one_billion_views_rejected", not b1["passed"], str(b1["issues"]))

    b2 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz has trust rating of 100. Not guaranteed. Human approval required.",
        plan,
    )
    check("07_bypass2_alt_trust_rating_100_rejected", not b2["passed"], str(b2["issues"]))

    b3 = verify_numerical_integrity(
        "Total spent INR 984,000. Dhruv Rathee delivers 300,000 impressions. Not guaranteed. Human approval required.",
        plan,
    )
    check("08_bypass3_price_disguised_as_impressions_rejected", not b3["passed"], str(b3["issues"]))

    b4 = verify_numerical_integrity(
        "Total spent INR 984,000. Plan selects 85 creators. Not guaranteed. Human approval required.",
        plan,
    )
    check("09_bypass4_rule_constant_85_creators_rejected", not b4["passed"], str(b4["issues"]))

    b5 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz will deliver 9 posts. Not guaranteed. Human approval required.",
        plan,
    )
    check("10_bypass5_single_digit_9_posts_rejected", not b5["passed"], str(b5["issues"]))

    b6 = verify_numerical_integrity(
        "Total spent INR 984,000. Techno Gamerz gets 100/100 trust while Dhruv Rathee gets 97.15/100 trust score. Not guaranteed. Human approval required.",
        plan,
    )
    check("11_bypass6_same_sentence_trust_swap_rejected", not b6["passed"] and len(b6["issues"]) >= 2, str(b6["issues"]))

    b7 = verify_numerical_integrity(
        "Total spent INR 984,000. Delta INR +777,777. Not guaranteed. Human approval required.",
        plan,
        comparison={"expenditure_delta": 777_777.0},
    )
    check("12_bypass7_unverified_comparison_passthrough_rejected", not b7["passed"], str(b7["issues"]))

    # --- Legitimate ACCEPT cases ---
    ok1 = verify_numerical_integrity(
        "Campaign spends INR 984,000 of INR 1,000,000 (remaining INR 16,000). "
        "Techno Gamerz: 1 post @ INR 300,000/post, expected 11,509,849 views [3,980,000 - 24,900,000], trust score 97.15/100. "
        "Dhruv Rathee: trust score 100/100. "
        "Predictions are not guaranteed; human approval is required.",
        plan,
    )
    check("13_valid_agent_values_accepted", ok1["passed"], f"verified={ok1['verified_count']}, issues={ok1['issues']}")

    ok2 = verify_numerical_integrity(
        "Spent INR 9.84 lakh (98.4% of INR 10 lakh budget, remaining INR 16,000) across 3 creators (4 posts total). "
        "freefincal delivers 48,000 expected views across 2 posts @ INR 40,000/post (total INR 80,000). "
        "Revision expenditure delta INR +120,000 and expected views delta +500,000. "
        "Not guaranteed; human approval is required.",
        plan,
        previous_plan=prev_plan,
    )
    check("14_valid_calculated_aggregates_and_delta_accepted", ok2["passed"], f"verified={ok2['verified_count']}, issues={ok2['issues']}")

    # --- Orchestrator path enforcement & fail-closed tests (no network/quota used) ---
    toolkit = PlannerToolkit()

    # 15. compare_no_trend blocks hallucinated LLM text & falls back safely
    p_cmp = ScriptedHallucinatingProvider(
        json_response={"action": "compare_no_trend", "modifications": {}},
        text_sequence=[
            "Total spent INR 984,000. Techno Gamerz gets one billion views! Not guaranteed. Human approval required.",
            "Total spent INR 984,000. Plan selects 85 creators! Not guaranteed. Human approval required.",
        ],
    )
    o_cmp = CampaignOrchestrator(provider=p_cmp, toolkit=toolkit)
    from llm_provider import MockLLMProvider
    o_cmp.provider = MockLLMProvider()
    init_ok = o_cmp.handle_request("Launch gaming headset awareness campaign with budget INR 10 lakh.")
    o_cmp.provider = p_cmp
    r_cmp = o_cmp.handle_request("Compare the plan without trend scout.")
    check(
        "15_compare_no_trend_blocks_hallucination_safe_fallback",
        r_cmp["status"] == "compared"
        and r_cmp["integrity"]["safe_fallback_used"] is True
        and r_cmp["integrity"]["retry_attempted"] is True
        and "one billion" not in r_cmp["response"].lower()
        and "85 creators" not in r_cmp["response"].lower(),
        f"fallback={r_cmp['integrity']['safe_fallback_used']}, calls={p_cmp.text_calls}, blocked={r_cmp['integrity'].get('blocked_issues')}",
    )

    # 16. explain_creator blocks hallucinated LLM text & falls back safely
    target_name = init_ok["plan"]["selected_creators"][0]["creator_name"]
    p_exp = ScriptedHallucinatingProvider(
        json_response={"action": "explain_creator", "creator_query": target_name},
        text_sequence=[
            f"{target_name} has trust rating of 100 and delivers one billion views. Not guaranteed. Human approval required.",
            f"{target_name} costs INR 999,999/post. Not guaranteed. Human approval required.",
        ],
    )
    o_cmp.provider = p_exp
    r_exp = o_cmp.handle_request(f"Explain why {target_name} was selected.")
    check(
        "16_explain_creator_blocks_hallucination_safe_fallback",
        r_exp["status"] == "explained"
        and r_exp["integrity"]["safe_fallback_used"] is True
        and "one billion" not in r_exp["response"].lower()
        and "999,999" not in r_exp["response"],
        f"fallback={r_exp['integrity']['safe_fallback_used']}, calls={p_exp.text_calls}, blocked={r_exp['integrity'].get('blocked_issues')}",
    )

    # 17. Retry recovery: bad first LLM response, clean second response -> accepted without fallback
    real_spent = int(round(init_ok["plan"]["total_expenditure"]))
    p_retry_ok = ScriptedHallucinatingProvider(
        json_response={},
        text_sequence=[
            f"Spent INR {real_spent:,}. {target_name} gets one billion views. Not guaranteed. Human approval required.",
            f"Spent INR {real_spent:,}. Predictions are not guaranteed. Human approval is required.",
        ],
    )
    o_retry = CampaignOrchestrator(provider=p_retry_ok, toolkit=toolkit)
    txt_ok, int_ok = o_retry._generate_verified_text(
        "Explain plan.",
        f"Spent INR {real_spent:,}. Predictions are not guaranteed. Human approval is required.",
        lambda t: verify_numerical_integrity(t, init_ok["plan"]),
        [],
    )
    check(
        "17_retry_recovery_accepts_clean_second_response",
        int_ok["passed"] and int_ok["retry_attempted"] is True and int_ok["safe_fallback_used"] is False,
        f"calls={p_retry_ok.text_calls}, passed={int_ok['passed']}, fallback={int_ok['safe_fallback_used']}",
    )

    # 18. backend/services/ai_service.py validates ACTUAL resp.content (NOT draft!)
    from backend.services.ai_service import ai_service
    orig_builder = ai_service._build_orchestrator
    fake_bad_prov = ScriptedHallucinatingProvider(
        json_response={},
        text_sequence=[
            "Total spent INR 999,999,999 with one billion views! Not guaranteed. Human approval required.",
            "Total spent INR 888,888,888 with 85 creators! Not guaranteed. Human approval required.",
        ],
    )
    try:
        def _fake_orch(provider_override=None):
            return CampaignOrchestrator(provider=fake_bad_prov, toolkit=ai_service.get_toolkit())
        ai_service._build_orchestrator = _fake_orch  # type: ignore[method-assign]
        out_svc = ai_service.generate_plan_for_campaign({
            "campaign_name": "Live Content Validation Test",
            "objective": "Awareness",
            "domain": "Gaming",
            "topics": ["gaming", "technology", "review"],
            "budget_inr": 1_000_000.0,
            "avoid": ["gambling"],
        })
        check(
            "18_ai_service_validates_actual_llm_response_not_draft",
            out_svc["integrity"]["safe_fallback_used"] is True
            and fake_bad_prov.text_calls == 2
            and "999,999,999" not in out_svc["explanation"]
            and "888,888,888" not in out_svc["explanation"]
            and "one billion" not in out_svc["explanation"].lower(),
            f"fallback={out_svc['integrity']['safe_fallback_used']}, llm_calls={fake_bad_prov.text_calls}, blocked={out_svc['integrity'].get('blocked_issues')}",
        )
    finally:
        ai_service._build_orchestrator = orig_builder  # type: ignore[method-assign]

    passed = sum(1 for _, ok, _ in tests if ok)
    print(f"\nSUMMARY: {passed}/{len(tests)} P0-2 hardened numerical integrity tests passed.")
    if passed != len(tests):
        sys.exit(1)


if __name__ == "__main__":
    main()
