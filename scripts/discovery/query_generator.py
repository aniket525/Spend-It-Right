"""Campaign-aware search query generator for Unseen Creator Discovery."""

import re

_STOPWORDS = {"a", "an", "and", "the", "for", "of", "in", "on", "to", "with", "by", "launch", "campaign", "2026", "2027", "revolution"}

_DOMAIN_TEMPLATES: dict[str, list[str]] = {
    "technology": ["{loc} technology reviewers", "{loc} gadget reviewers", "AI technology creators {loc}"],
    "consumer electronics": ["{loc} smartphone reviewers", "{loc} gadget reviewers", "consumer electronics reviews {loc}"],
    "gaming": ["{loc} gaming creators", "{loc} esports streamers", "PC mobile gaming reviews {loc}"],
    "education": ["{loc} education YouTube channels", "{loc} exam preparation teachers", "online learning creators {loc}"],
    "finance": ["{loc} personal finance creators", "{loc} investing education channels", "stock market explainers {loc}"],
    "fitness": ["{loc} fitness creators", "{loc} workout trainers", "health nutrition YouTube {loc}"],
    "food": ["{loc} food vloggers", "{loc} recipe cooking channels"],
    "travel": ["{loc} travel vloggers", "{loc} budget travel creators"],
    "beauty": ["{loc} beauty skincare creators", "{loc} makeup tutorial channels"],
    "fashion": ["{loc} fashion styling creators", "{loc} streetwear outfit channels"],
    "lifestyle": ["{loc} lifestyle vloggers", "{loc} daily vlog creators"],
    "sports": ["{loc} sports analysis channels", "{loc} cricket creators"],
    "news": ["{loc} news explainer channels", "{loc} current affairs creators"],
    "entertainment": ["{loc} comedy sketch creators", "{loc} entertainment channels"],
}

_UNRELATED_GUARD = {"finance", "beauty", "travel", "fitness", "food", "fashion"}


def generate_discovery_queries(campaign_input: dict, max_queries: int = 6) -> list[str]:
    """Generate focused, domain-specific creator discovery queries avoiding unrelated niches."""
    domain = str(campaign_input.get("domain", "")).strip()
    subdomain = str(campaign_input.get("subdomain", "")).strip()
    loc = str(campaign_input.get("target_location", "India")).strip() or "India"
    lang = str(campaign_input.get("language", "")).strip()
    raw_topics = campaign_input.get("topics") or []
    topics = [str(t).strip() for t in raw_topics if str(t).strip()]

    dom_l = domain.lower()
    queries: list[str] = []
    seen_norm: set[str] = set()

    def _add(q: str):
        qc = re.sub(r"\s+", " ", q).strip()
        qn = qc.lower()
        if not qc or qn in seen_norm:
            return
        # Guard: skip templates injecting unrelated categories unless the campaign explicitly asks for them
        for bad in _UNRELATED_GUARD:
            if bad in qn and bad not in dom_l and bad not in subdomain.lower() and not any(bad in t.lower() for t in topics):
                return
        seen_norm.add(qn)
        queries.append(qc)

    # 1. Domain + subdomain focused query
    if subdomain and domain:
        _add(f"{loc} {subdomain} {domain} creators")
    elif domain:
        for tmpl in _DOMAIN_TEMPLATES.get(dom_l, [f"{{loc}} {domain} YouTube creators"]):
            _add(tmpl.format(loc=loc))

    # 2. Topic-specific queries (substantive topics first)
    for topic in topics:
        toks = [w for w in re.findall(r"[A-Za-z0-9]+", topic.lower()) if w not in _STOPWORDS]
        if not toks:
            continue
        suffix = f" {lang}" if lang and lang.lower() not in topic.lower() else ""
        if domain and dom_l not in topic.lower():
            _add(f"{loc} {topic} {domain} reviewers{suffix}")
        else:
            _add(f"{loc} {topic} creators{suffix}")

    if not queries:
        _add(f"{loc} {domain or 'YouTube'} creators")

    return queries[:max_queries]
