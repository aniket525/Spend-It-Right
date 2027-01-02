"""Comprehensive 13-Domain Taxonomy, Cross-Domain Tagging & Niche Relevance Engine.

Preserves all 13 canonical primary domains (plus aliases for Project Phoenix compound
labels like "Technology & Gadgets", "Photography & Creativity", "Business & Entrepreneurship"):
  1. Technology   2. Finance    3. Education   4. Fashion     5. Fitness
  6. Food         7. Travel     8. Entertainment  9. Beauty   10. Lifestyle
 11. Gaming      12. Sports    13. News

Key guarantees:
  - Every creator gets ONE canonical primary_domain + optional secondary_domains & subcategory tags.
  - Broad domain classification is strictly SEPARATE from campaign-specific niche relevance.
  - Single ambiguous keywords never classify a creator into a domain or niche.
  - Electric mobility / EV campaigns require actual EV, scooter, automotive, battery, or charging
    evidence in recent video content — generic Gaming or smartphone creators do NOT qualify.
"""

from __future__ import annotations

import re
from typing import Any

# Canonical 13 primary domains -> subcategories -> unambiguous phrases & keywords
DOMAIN_TAXONOMY: dict[str, dict[str, list[str]]] = {
    "Technology": {
        "Artificial Intelligence": ["artificial intelligence", "ai tool", "ai tools", "ai model", "llm", "chatgpt", "gemini", "generative ai", "ai agent", "ai workflow", "prompt engineering", "deep learning"],
        "Machine Learning": ["machine learning", "neural network", "pytorch", "tensorflow", "data science", "computer vision", "nlp", "ml model"],
        "Automation": ["automation", "ai automation", "workflow automation", "no code", "zapier", "n8n", "make.com", "rpa", "automate"],
        "Robotics": ["robotics", "robot", "humanoid robot", "arduino", "raspberry pi", "autonomous robot", "mechatronics"],
        "Electric Vehicles": ["electric vehicle", "electric vehicles", "ev car", "ev review", "electric car", "electric bike", "electric motorcycle", "ola electric", "ather", "tata nexonev", "nexon ev", "mg zs ev", "byd", "tesla", "rivian", "zero emission"],
        "Electric Mobility": ["electric mobility", "e-mobility", "emobility", "ev mobility", "urban mobility", "micro mobility", "ev range", "ev subsidy", "fame 2", "ev ecosystem"],
        "Automotive Technology": ["automotive technology", "auto tech", "ev suv", "electric suv", "autonomous driving", "adas", "car tech", "connected car", "infotainment", "hybrid car", "automobile", "automotive", "car review", "bike review", "motorcycles", "ev startup"],
        "Electric Scooters": ["electric scooter", "electric scooters", "e-scooter", "escooter", "ather 450", "ola s1", "tvs iqube", "bajaj chetak", "vida v1", "scooty"],
        "Battery Technology": ["battery technology", "lithium ion", "lfp battery", "solid state battery", "battery pack", "battery swapping", "battery life ev", "kwh battery", "thermal management"],
        "Charging Infrastructure": ["charging infrastructure", "ev charging", "ev charger", "fast charger ev", "charging station", "home charger ev", "supercharger", "ccs2", "type 2 charger"],
        "Smartphones": ["smartphone", "smartphones", "iphone", "android", "samsung galaxy", "oneplus", "xiaomi", "redmi", "realme", "pixel phone", "iqoo", "vivo", "oppo", "mobile review", "phone unboxing", "camera test"],
        "Gadgets": ["gadget", "gadgets", "tech gadget", "wearable", "smartwatch", "earbuds", "tws", "power bank", "tech accessories"],
        "Computers": ["laptop", "laptops", "macbook", "desktop pc", "pc build", "motherboard", "ryzen", "intel core", "graphics card", "gpu", "cpu", "monitor", "gaming pc"],
        "Software": ["software", "saas", "operating system", "windows 11", "macos", "linux", "productivity app", "software review"],
        "Cybersecurity": ["cybersecurity", "cyber security", "ethical hacking", "infosec", "ransomware", "phishing", "penetration testing", "data privacy", "encryption", "vpn"],
        "Programming": ["programming", "coding", "python", "javascript", "typescript", "java", "cpp", "web development", "full stack", "developer", "api"],
        "Cloud Computing": ["cloud computing", "aws", "azure", "google cloud", "gcp", "kubernetes", "docker", "devops", "serverless", "microservices"],
        "Internet of Things": ["internet of things", "iot", "esp32", "smart sensor", "connected device", "home assistant"],
        "Smart Homes": ["smart home", "smart homes", "smart bulb", "smart lock", "alexa", "google home", "home automation", "robot vacuum"],
        "Consumer Electronics": ["consumer electronics", "home theatre", "soundbar", "oled tv", "4k tv", "bluetooth speaker", "tablet", "ipad", "airpods"],
        "Technology Reviews": ["tech review", "unboxing", "full review", "speed test", "battery test", "hands on", "comparison review", "benchmarks"],
        "Mobile Applications": ["mobile app", "mobile apps", "android app", "ios app", "app review", "play store", "app store"],
        "Drones": ["drone", "drones", "dji", "fpv drone", "quadcopter", "aerial cinematography"],
        "Telecommunications": ["5g", "telecom", "telecommunications", "jio", "airtel", "starlink", "satellite internet", "broadband", "wifi 7"],
        "Gaming Hardware": ["gaming headset", "gaming headsets", "gaming keyboard", "gaming mouse", "gaming mice", "gaming monitor", "gaming chair", "controller", "mech keyboard", "mechanical keyboard", "rtx"],
        "Smartphone Photography": ["smartphone photography", "mobile photography", "camera phone", "phone camera", "gcam", "computational photography"],
    },
    "Lifestyle": {
        "Daily Routine": ["daily routine", "my daily routine", "everyday routine", "day in my life", "spend the day"],
        "Daily Vlogs": ["daily vlog", "daily vlogs", "lifestyle vlog", "mini vlog", "life vlog"],
        "Morning Routine": ["morning routine", "5am morning", "morning habits", "morning reset"],
        "Night Routine": ["night routine", "evening routine", "bedtime routine", "sunday reset"],
        "Productivity": ["productivity", "time management", "focus tips", "notion template", "deep work", "study routine"],
        "Personal Development": ["personal development", "personal growth", "mindset", "goal setting", "life lessons"],
        "Minimalism": ["minimalism", "minimalist", "declutter", "capsule wardrobe", "simple living"],
        "Home Organisation": ["home organisation", "home organization", "room makeover", "desk setup", "closet organization", "kitchen organization"],
        "Work-Life Balance": ["work life balance", "work-life balance", "burnout", "remote work life", "corporate life"],
        "Family Lifestyle": ["family vlog", "family lifestyle", "parenting", "mom life", "indian family"],
        "Student Lifestyle": ["student lifestyle", "hostel life", "college vlog", "college routine", "campus life"],
        "Professional Lifestyle": ["office vlog", "corporate vlog", "9 to 5", "software engineer life", "day in life"],
        "Self Improvement": ["self improvement", "self-improvement", "discipline", "confidence building", "journaling"],
        "Habits": ["atomic habits", "habit tracker", "healthy habits", "good habits", "daily habits"],
        "Home Decor": ["home decor", "interior design", "apartment tour", "room tour", "home styling"],
        "Personal Experiences": ["storytime", "life update", "moving vlog", "my journey", "honest experience"],
    },
    "Gaming": {
        "PC Gaming": ["pc gaming", "pc game", "steam", "valorant", "counter strike", "cs2", "cyberpunk", "elden ring", "gta 5", "gta v", "minecraft"],
        "Mobile Gaming": ["mobile gaming", "bgmi", "pubg mobile", "free fire", "cod mobile", "genshin impact"],
        "Console Gaming": ["console gaming", "ps5", "playstation", "xbox", "nintendo switch"],
        "Gaming Accessories": ["gaming accessory", "gaming accessories", "gaming gear", "controller review", "gaming setup"],
        "Gaming Headsets": ["gaming headset", "gaming headsets", "wireless gaming headset", "headset review"],
        "Gaming Keyboards": ["gaming keyboard", "gaming keyboards", "mechanical keyboard"],
        "Gaming Mice": ["gaming mouse", "gaming mice", "lightweight mouse", "esports mouse"],
        "Esports": ["esports", "esports tournament", "scrims", "lan event", "pro player", "bgis", "vct"],
        "Game Reviews": ["game review", "before you buy", "gameplay review", "fps test"],
        "Game Streaming": ["game streaming", "livestream", "live stream", "twitch", "gaming stream"],
        "Gaming Tutorials": ["gaming tutorial", "sensitivity settings", "rank push", "clutch tips", "aim training"],
        "Competitive Gaming": ["competitive gaming", "ranked match", "tournament highlight", "esports match"],
        "Gaming Hardware": ["gaming hardware", "gaming laptop", "graphics card", "rtx 4090", "gaming monitor", "pc build"],
    },
    "Finance": {
        "Personal Finance": ["personal finance", "money management", "financial freedom", "financial literacy", "wealth management"],
        "Investing": ["investing", "investment", "long term investing", "value investing", "dividend investing", "portfolio"],
        "Stock Market": ["stock market", "share market", "nifty", "sensex", "equity", "intraday", "swing trading", "demat"],
        "Mutual Funds": ["mutual fund", "mutual funds", "sip", "index fund", "etf", "elss"],
        "Banking": ["banking", "savings account", "fixed deposit", "fd rates", "rbi", "upi", "neobank"],
        "Insurance": ["insurance", "term insurance", "health insurance", "life insurance", "claim settlement"],
        "Cryptocurrency": ["cryptocurrency", "crypto", "bitcoin", "ethereum", "blockchain", "web3", "defi"],
        "Financial Education": ["financial education", "compound interest", "inflation", "asset allocation", "emergency fund"],
        "Taxation": ["taxation", "income tax", "itr", "tax saving", "gst", "tax planning", "capital gains"],
        "Budgeting": ["budgeting", "expense tracker", "monthly budget", "50 30 20"],
        "Saving": ["saving money", "frugal living", "ppf", "nps", "retirement planning", "pension"],
        "Financial Planning": ["financial planning", "credit card", "credit score", "cibil", "home loan", "emi"],
        "Business Finance": ["business finance", "startup funding", "revenue model", "unit economics", "cash flow", "balance sheet", "venture capital"],
    },
    "Fitness": {
        "Gym": ["gym", "gym workout", "gym vlog", "gym motivation", "push pull legs"],
        "Weight Training": ["weight training", "strength training", "lifting", "deadlift", "squat", "bench press", "barbell", "dumbbell"],
        "Home Workouts": ["home workout", "home workouts", "bodyweight workout", "calisthenics", "no equipment workout"],
        "Nutrition": ["nutrition", "diet plan", "macros", "calories", "calorie deficit", "meal prep", "protein intake"],
        "Bodybuilding": ["bodybuilding", "hypertrophy", "bulking", "cutting", "physique", "biceps", "triceps", "abs workout"],
        "Yoga": ["yoga", "pranayama", "asana", "flexibility", "mobility", "pilates", "stretching"],
        "Weight Loss": ["weight loss", "fat loss", "belly fat", "transformation", "shred"],
        "Muscle Building": ["muscle building", "lean muscle", "muscle gain", "progressive overload"],
        "Sports Nutrition": ["sports nutrition", "whey protein", "creatine", "bcaa", "pre workout", "electrolytes", "supplement"],
        "Healthy Habits": ["healthy habits", "step count", "sleep hygiene", "cardio", "running", "marathon"],
        "Fitness Equipment": ["fitness equipment", "treadmill", "resistance bands", "pull up bar", "smart scale", "kettlebell"],
    },
    "Food": {
        "Cooking": ["cooking", "home cooking", "chef", "kitchen hacks", "easy cooking"],
        "Recipes": ["recipe", "recipes", "easy recipe", "healthy recipe", "quick recipe", "vegetarian recipe", "dessert recipe"],
        "Street Food": ["street food", "indian street food", "chaat", "food stall", "roadside food"],
        "Restaurants": ["restaurant", "restaurant review", "cafe review", "fine dining", "buffet", "food tour"],
        "Food Reviews": ["food review", "taste test", "trying viral food", "foodie"],
        "Baking": ["baking", "cake recipe", "sourdough", "cookies", "cupcake", "pastry"],
        "Indian Cuisine": ["biryani", "paneer", "masala", "curry", "dosa", "roti", "paratha", "thali", "sambar", "chutney", "indian food"],
        "Healthy Eating": ["healthy eating", "high protein meal", "salad recipe", "smoothie", "low calorie", "meal prep", "diet food"],
        "Food Vlogs": ["food vlog", "food vlogs", "mukbang", "eating challenge", "what i eat"],
        "Kitchen Appliances": ["kitchen appliance", "air fryer", "mixer grinder", "espresso machine", "oven", "induction"],
    },
    "Travel": {
        "Tourism": ["tourism", "tourist places", "places to visit", "sightseeing", "heritage site"],
        "Adventure Travel": ["adventure travel", "trekking", "camping", "hiking", "rafting", "paragliding", "scuba diving"],
        "Solo Travel": ["solo travel", "solo traveler", "solo trip", "backpacking"],
        "Budget Travel": ["budget travel", "cheap flights", "hostel", "backpacking india", "travel on budget"],
        "Luxury Travel": ["luxury travel", "5 star hotel", "luxury resort", "business class", "villa tour"],
        "Hotels": ["hotel review", "resort review", "homestay", "staycation", "airbnb"],
        "Travel Guides": ["travel guide", "travel itinerary", "complete itinerary", "visa guide", "packing list", "things to do"],
        "Road Trips": ["road trip", "bike trip", "car trip", "ladakh road trip", "spiti valley", "highway drive"],
        "Local Tourism": ["kashmir", "ladakh", "goa", "kerala", "himachal", "manali", "rishikesh", "rajasthan", "jaipur", "udaipur", "northeast india"],
        "Travel Photography": ["travel photography", "landscape photography", "drone shots", "cinematic travel"],
    },
    "Education": {
        "Online Learning": ["online learning", "online course", "full course", "crash course", "edtech", "e-learning"],
        "School Education": ["ncert", "cbse", "icse", "board exam", "class 10", "class 12", "school science"],
        "Higher Education": ["university", "college admission", "masters", "phd", "study abroad", "scholarships"],
        "Competitive Exams": ["upsc", "jee", "neet", "ssc", "gate", "cat exam", "mock test", "exam preparation", "syllabus"],
        "Career Guidance": ["career guidance", "resume tips", "interview preparation", "placement", "job tips", "salary negotiation"],
        "Programming Tutorials": ["coding tutorial", "python tutorial", "dsa", "algorithm", "programming course", "web dev tutorial"],
        "Language Learning": ["english grammar", "vocabulary", "spoken english", "ielts", "language learning"],
        "Science": ["physics", "chemistry", "biology", "quantum", "space science", "astrophysics", "science experiment"],
        "Mathematics": ["mathematics", "maths", "calculus", "algebra", "trigonometry", "statistics", "probability"],
        "Professional Skills": ["excel tutorial", "public speaking", "communication skills", "project management", "leadership"],
    },
    "Fashion": {
        "Men's Fashion": ["mens fashion", "men's fashion", "menswear", "men outfit", "grooming style"],
        "Women's Fashion": ["womens fashion", "women's fashion", "saree", "kurti", "lehenga", "ethnic wear"],
        "Clothing": ["clothing", "haul", "wardrobe", "zara haul", "myntra haul", "meesho haul", "outfit ideas"],
        "Streetwear": ["streetwear", "oversized tee", "cargo pants", "sneaker culture", "urban fashion"],
        "Footwear": ["footwear", "sneakers", "sneaker review", "running shoes", "boots", "loafers"],
        "Accessories": ["fashion accessories", "watch collection", "sunglasses", "bags", "jewellery"],
        "Fashion Reviews": ["fashion review", "try on haul", "fabric review", "brand review"],
        "Styling": ["styling", "how to style", "outfit styling", "color combination", "capsule wardrobe"],
        "Fashion Trends": ["fashion trends", "summer fashion", "winter fashion", "runway", "lookbook"],
    },
    "Beauty": {
        "Skincare": ["skincare", "skin care", "skincare routine", "sunscreen", "serum", "moisturizer", "cleanser", "toner", "retinol", "niacinamide", "spf"],
        "Haircare": ["haircare", "hair care", "shampoo", "conditioner", "hairfall", "hair mask", "scalp care"],
        "Makeup": ["makeup", "makeup tutorial", "bridal makeup", "lipstick", "foundation", "concealer", "eyeshadow", "mascara", "blush"],
        "Cosmetics": ["cosmetics", "beauty product", "swatch", "dupe review", "drugstore makeup"],
        "Grooming": ["grooming", "mens grooming", "beard care", "perfume review", "fragrance"],
        "Beauty Reviews": ["beauty review", "sunscreen review", "serum review", "honest skincare review"],
        "Personal Care": ["personal care", "body care", "lip balm", "body lotion", "hygiene routine"],
        "Dermatology Education": ["dermatologist", "acne treatment", "pigmentation", "salicylic acid", "hyaluronic acid", "sensitive skin", "oily skin"],
    },
    "Entertainment": {
        "Movies": ["movie review", "film review", "bollywood", "hollywood", "box office", "trailer breakdown", "ending explained"],
        "Web Series": ["web series", "netflix", "amazon prime", "hotstar", "season review", "episode breakdown"],
        "Comedy": ["comedy", "stand up comedy", "sketch comedy", "funny video", "parody", "roast"],
        "Music": ["music video", "song review", "cover song", "guitar cover", "independent music", "rap"],
        "Celebrity Content": ["celebrity interview", "bollywood news", "celebrity lifestyle", "podcast clip"],
        "Pop Culture": ["pop culture", "anime", "manga", "marvel", "dc comics", "fandom"],
        "Reaction Videos": ["reaction video", "reacting to", "first time watching"],
        "Television": ["tv show", "reality show", "bigg boss", "television review"],
        "Entertainment News": ["entertainment news", "movie release", "trailer launch", "ott release"],
    },
    "Sports": {
        "Cricket": ["cricket", "ipl", "virat kohli", "rohit sharma", "test match", "t20", "odi", "bcci", "icc"],
        "Football": ["football", "soccer", "premier league", "champions league", "la liga", "fifa", "messi", "ronaldo"],
        "Basketball": ["basketball", "nba", "dunk", "three pointer"],
        "Badminton": ["badminton", "bwf", "smash", "racket review"],
        "Sports Analysis": ["match analysis", "tactical analysis", "cricket analysis", "post match", "highlights"],
        "Sports Equipment": ["cricket bat", "football boots", "badminton racket", "sports gear"],
        "Athlete Training": ["athlete training", "bowling drills", "batting drills", "agility training", "speed drills"],
        "Sports News": ["sports news", "transfer news", "auction", "score update"],
    },
    "News": {
        "Current Affairs": ["current affairs", "daily news", "breaking news", "news analysis", "headlines"],
        "Technology News": ["tech news", "technology news", "ai news", "launch event", "apple event"],
        "Business News": ["business news", "market news", "economy news", "rbi policy", "ipo news", "corporate news"],
        "World News": ["world news", "geopolitics", "international news", "foreign policy", "global affairs"],
        "Local News": ["india news", "state news", "city news", "local news"],
        "Political News": ["politics", "political news", "election", "parliament", "policy analysis", "budget speech"],
        "Science News": ["science news", "isro", "nasa", "space mission", "discovery news", "climate news"],
    },
}

# Cross-domain label aliases mapping Phoenix compound names / older labels -> canonical 13 domains
DOMAIN_ALIASES: dict[str, str] = {
    "technology & gadgets": "Technology",
    "consumer electronics": "Technology",
    "automotive & electric mobility": "Technology",
    "electric mobility": "Technology",
    "finance & investment": "Finance",
    "business & entrepreneurship": "Finance",
    "business": "Finance",
    "fitness & nutrition": "Fitness",
    "beauty & skincare": "Beauty",
    "travel & tourism": "Travel",
    "food & lifestyle": "Food",
    "education & learning": "Education",
    "gaming & entertainment": "Gaming",
    "photography & creativity": "Technology",
    "photography": "Technology",
}

# Related secondary tags for known cross-domain niches
NICHE_CROSS_DOMAIN_MAP: dict[str, list[str]] = {
    "gaming headsets": ["Gaming", "Technology"],
    "gaming keyboards": ["Gaming", "Technology"],
    "gaming mice": ["Gaming", "Technology"],
    "gaming accessories": ["Gaming", "Technology"],
    "gaming hardware": ["Gaming", "Technology"],
    "electric vehicles": ["Technology", "Automotive Mobility"],
    "electric mobility": ["Technology", "Automotive Mobility"],
    "electric scooters": ["Technology", "Automotive Mobility"],
    "automotive technology": ["Technology", "Automotive Mobility"],
    "artificial intelligence": ["Technology", "Artificial Intelligence"],
    "automation": ["Technology", "Artificial Intelligence"],
    "smartphone photography": ["Technology", "Photography"],
    "travel photography": ["Travel", "Photography"],
    "sports nutrition": ["Fitness", "Food"],
    "healthy eating": ["Food", "Fitness"],
    "kitchen appliances": ["Food", "Technology"],
    "programming tutorials": ["Education", "Technology"],
    "technology news": ["News", "Technology"],
    "business news": ["News", "Finance"],
    "business finance": ["Finance", "Business"],
}


def canonicalize_domain(domain: str | None) -> str:
    d = str(domain or "").strip()
    dl = d.lower()
    if dl in DOMAIN_ALIASES:
        return DOMAIN_ALIASES[dl]
    for canon in DOMAIN_TAXONOMY:
        if canon.lower() == dl:
            return canon
    return d


def _compile_patterns() -> dict[str, dict[str, list[tuple[str, re.Pattern]]]]:
    out: dict[str, dict[str, list[tuple[str, re.Pattern]]]] = {}
    for dom, subs in DOMAIN_TAXONOMY.items():
        out[dom] = {}
        for sub, kws in subs.items():
            out[dom][sub] = [(kw, re.compile(rf"(?<!\w){re.escape(kw)}(?!\w)")) for kw in kws]
    return out


_PATTERNS = _compile_patterns()


def classify_creator_taxonomy(
    creator: dict[str, Any],
    fallback_domain: str | None = None,
) -> dict[str, Any]:
    """Classify a creator into ONE canonical primary domain + secondary domains & subcategory tags.

    Uses actual recent video titles/descriptions (+ channel description).
    Never assigns a domain solely from one ambiguous single keyword.
    """
    titles = creator.get("recent_titles") or []
    descs = creator.get("recent_descriptions") or []
    parts = [str(t) for t in titles] + [str(d) for d in descs]
    if creator.get("channel_description"):
        parts.append(str(creator["channel_description"]))
    text = " ".join(parts).lower()

    dom_scores: dict[str, float] = {}
    dom_signals: dict[str, set[str]] = {}
    matched_subs: list[str] = []
    secondary_tags: set[str] = set()

    for dom, sub_map in _PATTERNS.items():
        total_hits = 0.0
        uniq_sigs: set[str] = set()
        for sub, pats in sub_map.items():
            sub_hits = 0
            for kw, pat in pats:
                cnt = len(pat.findall(text))
                if cnt > 0:
                    sub_hits += cnt
                    uniq_sigs.add(kw)
            # Require >= 2 hits (or 1 multi-word phrase match) to tag subcategory
            if sub_hits >= 2 or (sub_hits == 1 and any(" " in kw and kw in uniq_sigs for kw, _ in pats)):
                matched_subs.append(sub)
                total_hits += min(sub_hits, 8)
                for cross_tag in NICHE_CROSS_DOMAIN_MAP.get(sub.lower(), []):
                    secondary_tags.add(cross_tag)
        if len(uniq_sigs) >= 2 or total_hits >= 3:
            dom_scores[dom] = total_hits
            dom_signals[dom] = uniq_sigs

    ranked_doms = sorted(dom_scores.items(), key=lambda x: -x[1])
    hint = canonicalize_domain(fallback_domain or creator.get("domain"))
    if ranked_doms:
        primary = ranked_doms[0][0]
        secondaries = [d for d, _ in ranked_doms[1:4] if d != primary]
    else:
        primary = hint if hint in DOMAIN_TAXONOMY else (hint or "Unknown")
        secondaries = []

    for st in sorted(secondary_tags):
        if st != primary and st not in secondaries:
            secondaries.append(st)

    return {
        "primary_domain": primary,
        "secondary_domains": secondaries[:4],
        "matched_subcategories": list(dict.fromkeys(matched_subs))[:8],
        "signal_counts": {d: len(s) for d, s in dom_signals.items()},
    }


def expand_niche_topics(domain: str, niche_text: str = "", topics: list[str] | None = None) -> list[str]:
    """Expand a user's campaign niche/description into unambiguous synonym phrases & keywords."""
    raw = " ".join([str(niche_text or ""), " ".join(topics or [])]).lower()
    expanded: list[str] = [str(t).strip().lower() for t in (topics or []) if str(t).strip()]
    canon = canonicalize_domain(domain)

    # Pull matching subcategories across taxonomy (not limited to selected domain!)
    for dom, sub_map in DOMAIN_TAXONOMY.items():
        for sub, kws in sub_map.items():
            sub_l = sub.lower()
            hit_sub = (sub_l in raw) or any(
                (kw in raw) for kw in kws if len(kw) >= 4
            )
            if hit_sub:
                expanded.extend(kws)
        if dom == canon and not niche_text and not topics:
            for kws in sub_map.values():
                expanded.extend(kws[:4])

    # Explicit compound niche expansions
    if any(p in raw for p in ("electric mobility", "ev ", "ev,", "automotive", "electric scooter", "electric vehicle", "e-mobility")):
        for sub in ("Electric Vehicles", "Electric Mobility", "Automotive Technology", "Electric Scooters", "Battery Technology", "Charging Infrastructure"):
            expanded.extend(DOMAIN_TAXONOMY["Technology"][sub])
    if "daily routine" in raw:
        for sub in ("Daily Routine", "Morning Routine", "Night Routine", "Daily Vlogs"):
            expanded.extend(DOMAIN_TAXONOMY["Lifestyle"][sub])
    if "ai automation" in raw or "automation" in raw:
        for sub in ("Artificial Intelligence", "Automation", "Machine Learning"):
            expanded.extend(DOMAIN_TAXONOMY["Technology"][sub])

    return list(dict.fromkeys(k.lower().strip() for k in expanded if k.strip()))


def score_campaign_niche_relevance(
    creator: dict[str, Any],
    campaign_domain: str,
    niche_text: str = "",
    topics: list[str] | None = None,
    min_matching_videos: int = 1,
) -> tuple[bool, dict[str, Any]]:
    """Evaluate campaign-specific niche relevance from ACTUAL recent video content.

    Strictly separates broad domain classification from campaign-specific niche fit:
      - If a specific niche is provided (e.g., "Automotive & Electric Mobility"),
        a creator MUST show actual recent video content matching that niche —
        a generic smartphone reviewer or Gaming creator will NOT pass.
    """
    titles = creator.get("recent_titles") or []
    descs = creator.get("recent_descriptions") or []
    n_videos = len(titles)
    if n_videos == 0:
        return False, {"reason": "No recent public videos to verify niche relevance.", "matching_videos": 0, "matched_terms": [], "score": 0.0}

    niche_terms = expand_niche_topics(campaign_domain, niche_text=niche_text, topics=topics)
    if not niche_terms:
        return False, {"reason": "No niche terms available.", "matching_videos": 0, "matched_terms": [], "score": 0.0}

    # For specific EV/mobility campaigns, strictly exclude ambiguous standalone words
    # (car, cars, bike, bikes, driving, vehicle) and require explicit EV/automotive signals!
    raw_niche = f"{niche_text} {' '.join(topics or [])}".lower()
    is_ev_mobility = any(x in raw_niche for x in ("electric mobility", "electric vehicle", "electric scooter", "automotive", "e-mobility", "ev launch", "ev "))
    strong_ev_phrases = {
        "electric car", "electric bike", "electric scooter", "electric scooters",
        "electric vehicle", "electric vehicles", "ev charging", "battery range test",
        "automotive review", "ev ownership experience", "electric mobility",
        "charging infrastructure", "vehicle range test", "nexon ev", "tata nexon ev",
        "ola electric", "ola s1", "ather", "ather 450", "tvs iqube", "bajaj chetak",
        "mg zs ev", "electric suv", "ev suv", "ev car", "ev review", "ev range",
        "charging station", "battery pack", "battery swapping", "e-mobility",
        "auto tech", "automotive technology", "ev startup", "solid state battery",
        "lfp battery", "home charger ev", "range test",
    }
    if is_ev_mobility:
        ev_terms: list[str] = list(strong_ev_phrases)
        ev_terms.extend(["ev", "evs", "escooter", "e-scooter", "automotive", "automobile", "tesla", "byd", "rivian", "adas", "hybrid car", "connected car"])
        niche_terms = list(dict.fromkeys(ev_terms))

    pats = [(t, re.compile(rf"(?<!\w){re.escape(t)}(?!\w)")) for t in niche_terms]
    matching_videos = 0
    matched_terms: dict[str, int] = {}
    sample_titles: list[str] = []
    for idx, title in enumerate(titles):
        desc = descs[idx] if idx < len(descs) else ""
        blob = f"{title} {desc}".lower()
        hits = [t for t, p in pats if p.search(blob)]
        if hits:
            matching_videos += 1
            if len(sample_titles) < 3:
                sample_titles.append(str(title))
            for h in hits:
                matched_terms[h] = matched_terms.get(h, 0) + 1

    # Strict domain-level exclusion for EV/mobility consumer-product launch campaigns:
    # Creators whose primary domain is Gaming, Finance/Stock Market, Education, or Entertainment
    # do NOT automatically qualify — even if they mention an EV brand ticker or generic tech words.
    dom_l = str(creator.get("domain") or "").strip().lower()
    name_l = str(creator.get("creator_name") or "").strip().lower()
    niche_tier = "excluded_non_ev"
    is_secondary_sector = False
    is_excluded_domain = False
    if is_ev_mobility:
        if dom_l in ("gaming", "education", "entertainment", "sports", "beauty", "fashion", "food", "fitness"):
            is_excluded_domain = True
        elif dom_l in ("finance", "news") or any(w in name_l for w in ("stock market", "government", "investing", "trading", "finance")):
            is_secondary_sector = True

    strong_phrase_hits = [t for t in matched_terms if t in strong_ev_phrases]
    distinct_terms = len(matched_terms)
    top_terms = [k for k, _ in sorted(matched_terms.items(), key=lambda x: -x[1])[:8]]

    if is_ev_mobility:
        strong_phrase_multi = any(matched_terms[p] >= 2 for p in strong_phrase_hits)
        if is_excluded_domain:
            audit_status = "rejected_unrelated"
            niche_tier = "excluded_non_ev"
            passed = False
        elif is_secondary_sector:
            audit_status = "manual_review" if (matching_videos >= 2 and (distinct_terms >= 2 or strong_phrase_multi)) else "rejected_unrelated"
            niche_tier = "secondary_finance_news_policy"
            passed = False
        elif matching_videos >= max(2, min_matching_videos) and (distinct_terms >= 2 or strong_phrase_multi):
            audit_status = "validated_relevant"
            passed = True
            ratio = matching_videos / max(n_videos, 1)
            if any(w in name_l for w in ("auto", "ev ", "electric", "rides", "rushlane", "mobility")) or ratio >= 0.45:
                niche_tier = "dedicated_ev" if any(t in matched_terms for t in ("electric vehicle", "electric scooter", "nexon ev", "ev car", "ev charging", "electric mobility")) else "automotive_reviewer"
            elif any(t in matched_terms for t in ("battery pack", "charging infrastructure", "solid state battery", "lfp battery", "battery swapping")):
                niche_tier = "ev_battery_specialist"
            else:
                niche_tier = "tech_with_ev_coverage"
        elif (matching_videos >= 1 and len(strong_phrase_hits) >= 1) or (matching_videos >= 2 and distinct_terms == 1):
            audit_status = "manual_review"
            niche_tier = "tech_with_ev_coverage"
            passed = False
        else:
            audit_status = "rejected_unrelated"
            niche_tier = "excluded_non_ev"
            passed = False
    else:
        if matching_videos >= min_matching_videos and (matching_videos >= 2 or distinct_terms >= 2):
            audit_status = "validated_relevant"
            niche_tier = "validated_niche_match"
            passed = True
        elif matching_videos >= 1 and distinct_terms >= 1:
            audit_status = "manual_review"
            niche_tier = "weak_niche_match"
            passed = False
        else:
            audit_status = "rejected_unrelated"
            niche_tier = "excluded_unrelated"
            passed = False

    # Priority scoring strictly rewards dedicated EV > automotive reviewer > battery specialist > tech w/ EV
    tier_bonus = {
        "dedicated_ev": 1.0,
        "automotive_reviewer": 0.90,
        "ev_battery_specialist": 0.85,
        "tech_with_ev_coverage": 0.72,
    }
    base_score = min(1.0, (matching_videos / max(n_videos, 1)) * 1.4)
    score = round(base_score * tier_bonus.get(niche_tier, 0.5) if passed else 0.0, 3)

    if is_excluded_domain:
        reason = f"Excluded: primary domain '{creator.get('domain')}' is unrelated to EV/automotive product launches."
    elif is_secondary_sector:
        reason = f"Excluded from primary product launch: '{creator.get('domain')}' / finance-news-policy channel (secondary PR/policy fit only)."
    elif passed:
        reason = f"Verified [{niche_tier}] via {matching_videos}/{n_videos} recent videos matching explicit EV/automotive signals {top_terms}."
    elif audit_status == "manual_review":
        reason = f"Needs manual review: {matching_videos}/{n_videos} recent videos matched {top_terms}."
    else:
        reason = f"Insufficient EV/automotive content: {matching_videos}/{n_videos} recent videos matched {top_terms}."

    return passed, {
        "matched": passed,
        "audit_status": audit_status,
        "niche_tier": niche_tier,
        "primary_domain": creator.get("domain") or "",
        "is_ev_mobility_niche": is_ev_mobility,
        "videos_checked": n_videos,
        "matching_videos": matching_videos,
        "relevant_video_count": matching_videos,
        "match_ratio": round(matching_videos / max(n_videos, 1), 3),
        "matched_terms": top_terms,
        "distinct_signals": distinct_terms,
        "strong_phrase_hits": strong_phrase_hits[:6],
        "sample_matching_titles": sample_titles,
        "relevant_video_titles": sample_titles,
        "score": score,
        "classification_reason": reason,
        "reason": reason,
    }
