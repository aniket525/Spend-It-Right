import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from llm_provider import GeminiHTTPProvider, LLMProviderError
from orchestrator_agent import CampaignOrchestrator
from planner_tools import PlannerToolkit


def main():
    load_dotenv(BASE_DIR / ".env")
    out_path = BASE_DIR / "reports" / "orchestrator" / "live_gemini_test_results.json"

    if not os.getenv("GEMINI_API_KEY"):
        res = {
            "live_status": "BLOCKED_MISSING_KEY",
            "message": "GEMINI_API_KEY not found in .env or environment. Add GEMINI_API_KEY=<your_key> to .env and re-run.",
            "tests_run": 0,
            "tests_passed": 0,
        }
        out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(res["message"])
        return

    with open(BASE_DIR / "models" / "orchestrator" / "orchestrator_config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    target_model = cfg.get("default_gemini_model", "gemini-3.8-flash")
    provider = GeminiHTTPProvider(model=target_model, pricing_table=cfg.get("pricing_per_1m_tokens_usd", {}))
    models = provider.list_available_models()
    is_avail = target_model in models
    flash_models = [m for m in models if "flash" in m and "gemini" in m]
    if not is_avail:
        res = {
            "live_status": "MODEL_UNAVAILABLE",
            "requested_model": target_model,
            "endpoint": f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent",
            "available_flash_models": flash_models,
            "message": f"Requested model '{target_model}' was not returned by list_available_models().",
        }
        out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(res["message"], "Available flash models:", flash_models)
        return

    print("Loading PlannerToolkit once...", flush=True)
    toolkit = PlannerToolkit()
    orch = CampaignOrchestrator(provider=provider, toolkit=toolkit)
    try:
        print("Running NL campaign request...", flush=True)
        r_nl = orch.handle_request("Launch awareness campaign for a budget gaming headset in gaming and technology with budget ₹10 lakh, avoid gambling.")
        print("Running missing-budget clarification...", flush=True)
        r_miss = CampaignOrchestrator(provider=provider, toolkit=toolkit).handle_request("Launch awareness campaign for a gaming headset in gaming and technology.")
        print("Running follow-up budget modification...", flush=True)
        r_follow = orch.handle_request("Increase the budget to ₹12 lakh.")
        res = {
            "live_status": "EXECUTED",
            "model": target_model,
            "endpoint": f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent",
            "model_listed_available": is_avail,
            "available_flash_models": flash_models,
            "nl_status": r_nl.get("status"),
            "nl_spent": r_nl.get("plan", {}).get("total_expenditure"),
            "nl_integrity": r_nl.get("integrity"),
            "nl_usage": r_nl.get("usage"),
            "missing_budget_status": r_miss.get("status"),
            "followup_status": r_follow.get("status"),
            "followup_spent": r_follow.get("plan", {}).get("total_expenditure"),
            "followup_usage": r_follow.get("usage"),
        }
    except LLMProviderError as exc:
        res = {
            "live_status": "API_ERROR",
            "model": target_model,
            "endpoint": f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent",
            "model_listed_available": is_avail,
            "available_flash_models": flash_models,
            "error": str(exc),
        }
    out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"Live Gemini result ({res['live_status']}) saved to {out_path}")


if __name__ == "__main__":
    main()
