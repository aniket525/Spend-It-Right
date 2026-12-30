def get_rate_card_price(followers: int | float) -> tuple[str, int]:
    """
    Official EnCode 2027 competition rate card (PDF Page 7).
    Returns (band_label, price_per_post_inr).
    """
    if followers is None or isinstance(followers, bool):
        raise ValueError(f"Invalid follower count: {followers!r}")
    try:
        f = int(followers)
    except (TypeError, ValueError):
        raise ValueError(f"Non-numeric follower count: {followers!r}")
    if f < 0:
        raise ValueError(f"Negative follower count not allowed: {f}")

    if f < 10_000:
        return "Under 10,000", 5_000
    if f <= 49_999:
        return "10,000 to 49,999", 12_000
    if f <= 249_999:
        return "50,000 to 249,999", 40_000
    if f <= 999_999:
        return "250,000 to 999,999", 120_000
    return "1,000,000 or more", 300_000
