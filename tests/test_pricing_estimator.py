import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
from pricing_estimator import estimate_creator_pricing


def main():
    # Two creators in the SAME 1M+ tier (both benchmark ₹3,00,000) with very different views must get distinct estimates
    mega_high = estimate_creator_pricing(
        subscribers=33_500_000, domain="Education",
        historical_views=[12_000_000, 14_000_000, 13_500_000, 11_800_000, 15_000_000] * 4,
        engagement_rate=4.8,
    )
    mega_low = estimate_creator_pricing(
        subscribers=1_500_000, domain="Technology",
        historical_views=[25_000, 30_000, 22_000, 28_000, 31_000] * 4,
        engagement_rate=2.1,
    )
    assert mega_high["benchmark_price_inr"] == 300_000
    assert mega_low["benchmark_price_inr"] == 300_000
    assert mega_high["estimated_price_inr"] > mega_low["estimated_price_inr"]
    assert mega_high["price_range_low_inr"] <= mega_high["estimated_price_inr"] <= mega_high["price_range_high_inr"]
    assert mega_high["pricing_confidence"] == "high"

    # Small creator with missing engagement
    small = estimate_creator_pricing(subscribers=8_000, domain="Fashion", historical_views=[4_000, 5_000, 4_500])
    assert small["benchmark_price_inr"] == 5_000
    assert small["pricing_confidence"] == "low"
    assert small["estimated_price_inr"] >= 2_500

    # Zero-history fallback
    empty = estimate_creator_pricing(subscribers=150_000, domain="Finance", historical_views=[])
    assert empty["benchmark_price_inr"] == 40_000
    assert empty["estimated_price_inr"] > 0

    print("ALL PRICING ESTIMATOR UNIT TESTS PASSED!")
    print("mega_high:", mega_high["estimated_price_inr"], "| mega_low:", mega_low["estimated_price_inr"], "| small:", small["estimated_price_inr"])


if __name__ == "__main__":
    main()
