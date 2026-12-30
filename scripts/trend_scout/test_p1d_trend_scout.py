"""P1-D verification tests for updated TrendScoutAgent."""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
from trend_scout_agent import TrendScoutAgent

TUNING_DATES = [
    "2026-08-06T00:00:00Z",
    "2026-08-13T00:00:00Z",
    "2026-08-20T00:00:00Z",
    "2026-08-27T00:00:00Z",
    "2026-09-03T00:00:00Z",
]


def main():
    agent = TrendScoutAgent()
    passed = 0
    total = 0

    def check(name, cond, detail=""):
        nonlocal passed, total
        total += 1
        status = "PASS" if cond else "FAIL"
        print(f"[{status}] {name} {detail}")
        if cond:
            passed += 1

    # 1. Config & unused artifact handling
    check("01_selected_model_exp_smoothing", agent.selected_model == "ExpSmoothing", f"got={agent.selected_model}")
    check("02_ridge_not_loaded", agent.ridge_model is None and len(agent.unused_artifacts) == 1, f"unused={agent.unused_artifacts}")

    # 2. Tuning dates produce both rising and declining topics
    for d in TUNING_DATES:
        out = agent.predict(d)
        r = out["rising_topic_count"]
        dec = out["declining_topic_count"]
        check(
            f"03_balanced_directions_{d[:10]}",
            r > 0 and dec > 0 and len(out["top_10_topics"]) == 10,
            f"elig={out['eligible_topic_count']} rising={r} stable={out['stable_topic_count']} declining={dec} noise={out['noise_topic_count']}",
        )

    # 3. Noise flagging vs exclusion
    out_all = agent.predict("2026-08-20T00:00:00Z", exclude_noise_topics=False)
    out_clean = agent.predict("2026-08-20T00:00:00Z", exclude_noise_topics=True)
    flagged = [t for t in out_all["all_eligible_topics"] if t["is_noise_topic"]]
    check("04_noise_topics_flagged", len(flagged) > 0 and all(t["topic_type"] == "historical_term" for t in flagged), f"flagged={len(flagged)}")
    check("05_exclude_noise_works", out_clean["noise_topic_count"] == 0 and all(not t["is_noise_topic"] for t in out_clean["all_eligible_topics"]), f"clean_elig={out_clean['eligible_topic_count']}")

    # 4. Input validation
    for label, bad_date in [("empty", ""), ("invalid", "not-a-date"), ("no_history", "2000-01-01T00:00:00Z")]:
        raised = False
        try:
            agent.predict(bad_date)
        except ValueError:
            raised = True
        check(f"06_rejects_{label}_date", raised)

    # 5. Top-3 clean tuning preview
    print("\nTop 5 non-noise topics on 2026-09-03:")
    out_sep = agent.predict("2026-09-03T00:00:00Z", exclude_noise_topics=True)
    for i, t in enumerate(out_sep["top_10_topics"][:5], 1):
        print(f"  {i}. {t['topic_name']} | growth={t['predicted_growth']} ({t['trend_direction']}) | 4w={t['prev_4w_posts']} 8w={t['prev_8w_posts']} 8-12w={t['prev_8w_12w_posts']}")

    print(f"\nSUMMARY: {passed}/{total} PASSED")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
