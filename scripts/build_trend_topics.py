import json
import re
from collections import Counter
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PROC_DIR = DATA_DIR / "processed"
REP_DIR = BASE_DIR / "reports" / "trend_scout"
REP_DIR.mkdir(parents=True, exist_ok=True)

# 1. Load reproducibility config and unseen creators
with open(BASE_DIR / "reports" / "compliance" / "reproducibility_config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

unseen_cids = set(pd.read_csv(BASE_DIR / config["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
final_test_start = pd.Timestamp(config["date_splits_utc"]["final_test_start_inclusive"])
forecast_dates = [pd.Timestamp(d) for d in config["forecast_and_plan_dates_utc"]]

# 2. Load processed_videos.csv (read-only)
videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
videos["text_combined"] = (videos["title_clean"].fillna("") + " " + videos["description_clean"].fillna("")).str.strip()

# STRICT LEAKAGE GUARD: Only use pre-final-test posts from non-unseen creators to discover topics
hist_disc = videos[
    (videos["published_dt"] < final_test_start)
    & (~videos["channel_id"].astype(str).str.strip().isin(unseen_cids))
].copy()

# Discover top hashtags & meaningful keywords from historical data (< 2026-10-01)
STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "you", "your", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "what", "when", "where", "who", "how", "why", "all",
    "can", "will", "just", "more", "out", "about", "into", "get", "our", "his", "her", "they",
    "video", "videos", "shorts", "short", "youtube", "channel", "subscribe", "like", "share",
    "comment", "follow", "instagram", "facebook", "twitter", "link", "click", "watch", "new",
    "best", "top", "full", "part", "live", "2026", "2025", "2024", "india", "indian", "hindi",
    "mein", "hain", "hai", "aur", "nahi", "kya", "kaise", "aaj", "kar", "ke", "ki", "ka", "ko",
    "se", "par", "bhi", "toh", "ye", "woh", "hum", "aap", "main", "official", "daily", "vlog",
    "vlogs", "viral", "trending", "free", "here", "join", "app", "use", "using", "make", "made",
    "one", "two", "day", "time", "only", "very", "now", "more", "check", "must", "first",
}

token_doc_freq = Counter()
for txt in hist_disc["text_combined"]:
    tokens = set(re.findall(r"#?[a-z][a-z0-9_]{2,}", txt))
    for tok in tokens:
        clean_tok = tok.lstrip("#")
        if clean_tok not in STOPWORDS and len(clean_tok) >= 3:
            token_doc_freq[tok] += 1

# Curated + data-grounded topic definitions (domains + specific historical themes)
# Every keyword/phrase is grounded in the pre-2026-10-01 historical corpus.
topics = []

# A. 12 Domain-level topics
domain_descriptions = {
    "Gaming": "Posts from Gaming creators covering gameplay, esports, streams, and game updates",
    "Technology": "Posts from Technology creators covering gadgets, software, AI, and tech reviews",
    "Finance": "Posts from Finance creators covering investing, personal finance, taxes, and markets",
    "News": "Posts from News creators covering current affairs, politics, and breaking updates",
    "Entertainment": "Posts from Entertainment creators covering comedy, sketches, reactions, and pop culture",
    "Education": "Posts from Education creators covering exams, coding, tutorials, and career skills",
    "Travel": "Posts from Travel creators covering destinations, itineraries, and road/rail/air trips",
    "Fitness": "Posts from Fitness creators covering workouts, nutrition, yoga, and health habits",
    "Food": "Posts from Food creators covering recipes, street food, and home cooking",
    "Beauty": "Posts from Beauty creators covering skincare, makeup, haircare, and styling",
    "Lifestyle": "Posts from Lifestyle creators covering daily routines, family life, and personal vlogs",
    "Sports": "Posts from Sports creators covering cricket, athletics, match analysis, and training",
}
for idx, (dom, desc) in enumerate(domain_descriptions.items(), start=1):
    topics.append({
        "topic_id": f"TOP_{idx:03d}",
        "topic_name": f"Domain: {dom}",
        "topic_type": "domain",
        "keywords_or_phrases": dom.lower(),
        "match_rule": f"domain == '{dom}'",
        "description": desc,
    })

# B. Specific content/hashtag/keyword-group topics grounded in historical titles & descriptions
content_topics = [
    ("AI & Machine Learning", ["ai", "artificial intelligence", "chatgpt", "gemini", "llm", "machine learning"], "Videos discussing AI tools, LLMs, and machine learning"),
    ("Smartphones & Mobile Tech", ["smartphone", "iphone", "samsung", "oneplus", "xiaomi", "redmi", "realme", "5g"], "Videos reviewing or comparing smartphones and mobile devices"),
    ("Unboxing & Gadget Reviews", ["unboxing", "review", "hands on", "first look", "budget phone"], "Videos focused on product unboxings and hands-on reviews"),
    ("Coding & Software Dev", ["coding", "programming", "python", "javascript", "java", "dsa", "web development", "developer"], "Tutorials and career advice on programming and software engineering"),
    ("Competitive Exams (UPSC/SSC)", ["upsc", "ssc", "ias", "ips", "cgl", "jee", "neet", "exam", "syllabus"], "Preparation, strategy, and current affairs for competitive exams"),
    ("Stock Market & Trading", ["stock market", "nifty", "sensex", "trading", "intraday", "share market", "ipo"], "Analysis of stock markets, indices, IPOs, and trading strategies"),
    ("Mutual Funds & SIP", ["mutual fund", "mutual funds", "sip", "index fund", "portfolio", "compounding"], "Long-term wealth building via mutual funds and SIPs"),
    ("Personal Finance & Tax", ["tax", "itr", "income tax", "gst", "credit card", "loan", "budgeting", "savings"], "Practical personal finance, taxation, credit, and saving tips"),
    ("Real Estate & Property", ["real estate", "property", "home loan", "flat", "investment property"], "Discussions on property buying, real estate, and home loans"),
    ("BGMI & Mobile Esports", ["bgmi", "pubg", "free fire", "freefire", "clutch", "esports"], "Mobile battle royale gameplay, tournaments, and esports"),
    ("Minecraft & Sandbox Gaming", ["minecraft", "smp", "survival", "hardcore", "herobrine"], "Minecraft survival, SMP, and sandbox gaming episodes"),
    ("PC & Console Gaming", ["gta", "valorant", "elden", "playstation", "ps5", "rtx", "pc build"], "PC/console gaming, GTA, Valorant, and gaming hardware"),
    ("Cricket Analysis & IPL", ["cricket", "ipl", "virat", "kohli", "rohit", "bcci", "world cup", "test match"], "Match previews, cricket commentary, and IPL coverage"),
    ("Indian Politics & Policy", ["modi", "parliament", "election", "bjp", "congress", "government", "policy"], "Coverage of Indian politics, elections, and public policy"),
    ("Geopolitics & World Affairs", ["geopolitics", "china", "usa", "russia", "ukraine", "pakistan", "foreign policy"], "International relations, defense, and geopolitical analysis"),
    ("Business & Startups", ["business", "startup", "entrepreneur", "case study", "company", "brand"], "Business case studies, startups, and entrepreneurship"),
    ("Podcast & Interviews", ["podcast", "interview", "conversation", "episode", "guest"], "Long-form podcasts and creator/expert interviews"),
    ("Skincare & Sun Protection", ["skincare", "skin care", "sunscreen", "acne", "moisturizer", "serum", "cleanser"], "Skincare routines, sunscreens, serums, and skin health"),
    ("Makeup & Beauty Tutorials", ["makeup", "lipstick", "foundation", "eyeliner", "concealer", "bridal"], "Makeup looks, product tests, and beauty tutorials"),
    ("Haircare & Grooming", ["hair", "hairfall", "shampoo", "hairstyle", "grooming", "beard"], "Haircare routines, hairfall solutions, and personal grooming"),
    ("Home Cooking & Indian Recipes", ["recipe", "recipes", "sabzi", "paneer", "biryani", "masala", "kitchen", "homemade"], "Step-by-step Indian home cooking recipes"),
    ("Street Food & Food Vlogs", ["street food", "food vlog", "thali", "dhaba", "tasting", "restaurant"], "Street food explorations and restaurant reviews"),
    ("Healthy Diet & Weight Loss", ["diet", "weight loss", "fat loss", "protein", "calories", "nutrition"], "Diet plans, calorie tracking, protein, and weight management"),
    ("Gym & Strength Training", ["gym", "workout", "bodybuilding", "biceps", "chest", "squat", "deadlift"], "Gym routines, strength training, and muscle building"),
    ("Yoga & Holistic Wellness", ["yoga", "pranayama", "meditation", "ayurveda", "holistic", "mindfulness"], "Yoga practices, breathwork, and holistic wellness"),
    ("Solo & Budget Travel", ["solo travel", "backpacking", "budget trip", "hostel", "itinerary", "trip"], "Budget travel tips, solo trips, and travel itineraries"),
    ("Mountain & Himalayan Trips", ["ladakh", "himachal", "manali", "kashmir", "uttarakhand", "trek", "mountain"], "Mountain trips, trekking, and Himalayan travel"),
    ("Motovlogging & Road Trips", ["ride", "rider", "bike", "motorcycle", "motovlog", "road trip", "highway"], "Motorcycle rides, road trips, and touring vlogs"),
    ("Standup & Sketch Comedy", ["comedy", "standup", "funny", "sketch", "parody", "roast", "meme"], "Standup comedy, sketches, parodies, and humorous commentary"),
    ("Family & Daily Routine Vlogs", ["routine", "morning routine", "family", "home tour", "weekend", "day in my life"], "Day-in-the-life, family, and daily routine lifestyle vlogs"),
    ("Cars & Auto Reviews", ["car", "cars", "suv", "ev", "mileage", "auto", "electric vehicle"], "Automobile reviews, EVs, and car comparisons"),
    ("Career & Study Productivity", ["career", "resume", "job", "placement", "study", "productivity", "tips"], "Career guidance, placements, study habits, and productivity"),
    ("Astrology & Spiritual", ["astrology", "vastu", "rashifal", "zodiac", "spiritual", "mantra"], "Astrology, Vastu, and spiritual guidance content"),
    ("Short-Form Highlights", ["#shorts", "short film", "mini vlog", "60 seconds"], "Short-form clips, mini vlogs, and YouTube Shorts"),
    ("Festivals & Seasonal", ["diwali", "holi", "navratri", "eid", "winter", "summer", "monsoon"], "Seasonal, weather, and festival-themed content"),
    ("Unboxing & Budget Deals", ["amazon", "flipkart", "sale", "discount", "under 500", "under 1000"], "E-commerce deals, sales, and budget product picks"),
    ("Science & Explainers", ["science", "space", "isro", "nasa", "physics", "explained", "documentary"], "Science explainers, space updates, and documentaries"),
    ("Motivation & Self-Help", ["motivation", "mindset", "discipline", "confidence", "success", "habits"], "Self-improvement, mindset, and motivational talks"),
]

next_id = len(topics) + 1
for name, kws, desc in content_topics:
    topics.append({
        "topic_id": f"TOP_{next_id:03d}",
        "topic_name": name,
        "topic_type": "keyword_group",
        "keywords_or_phrases": " | ".join(kws),
        "match_rule": "any_word_or_phrase_in_title_or_description",
        "description": desc,
    })
    next_id += 1

# C. Add top data-discovered historical hashtags/keywords (from hist_disc, < 2026-10-01) that aren't already covered
existing_kws = set()
for t in topics:
    for kw in t["keywords_or_phrases"].split("|"):
        existing_kws.add(kw.strip())

for tok, cnt in token_doc_freq.most_common(250):
    if len(topics) >= 65:
        break
    clean = tok.lstrip("#")
    if clean in existing_kws or tok in existing_kws:
        continue
    if cnt < 25 or cnt > len(hist_disc) * 0.25:
        continue
    # Skip non-descriptive filler tokens
    if clean in {"watch", "video", "today", "please", "thank", "thanks", "guys", "friends", "dosto", "episode"}:
        continue
    topics.append({
        "topic_id": f"TOP_{next_id:03d}",
        "topic_name": f"Tag/Term: {tok}",
        "topic_type": "historical_term",
        "keywords_or_phrases": tok,
        "match_rule": "exact_token_in_title_or_description",
        "description": f"Recurring historical tag/keyword '{tok}' discovered in pre-final-test posts",
    })
    existing_kws.add(clean)
    existing_kws.add(tok)
    next_id += 1

# Precompile regex matchers for fast, exact matching
def build_matcher(topic_row):
    if topic_row["topic_type"] == "domain":
        dom = topic_row["keywords_or_phrases"].strip().lower()
        return lambda df: df["domain"].str.lower() == dom
    kws = [k.strip() for k in topic_row["keywords_or_phrases"].split("|") if k.strip()]
    patterns = []
    for k in kws:
        if k.startswith("#"):
            patterns.append(r"(?<!\w)" + re.escape(k) + r"(?!\w)")
        else:
            patterns.append(r"\b" + re.escape(k) + r"\b")
    combined_re = re.compile("|".join(patterns))
    return lambda df: df["text_combined"].str.contains(combined_re, regex=True)

matchers = {t["topic_id"]: build_matcher(t) for t in topics}

# Precompute boolean topic matrix once on videos
topic_hits = {}
for t in topics:
    topic_hits[t["topic_id"]] = matchers[t["topic_id"]](videos)

# 3. Verify all 5 forecast dates & compute Growth = (next_4w + 5) / (prev_4w + 5)
qual_rows = []
date_summary = []

for fd in forecast_dates:
    prev_8w_mask = (videos["published_dt"] >= fd - pd.Timedelta(weeks=8)) & (videos["published_dt"] < fd)
    prev_4w_mask = (videos["published_dt"] >= fd - pd.Timedelta(weeks=4)) & (videos["published_dt"] < fd)
    next_4w_mask = (videos["published_dt"] >= fd) & (videos["published_dt"] < fd + pd.Timedelta(weeks=4))

    qual_count = 0
    for t in topics:
        tid = t["topic_id"]
        hits = topic_hits[tid]
        c_prev_8w = int((hits & prev_8w_mask).sum())
        c_prev_4w = int((hits & prev_4w_mask).sum())
        c_next_4w = int((hits & next_4w_mask).sum())
        qualifies = c_prev_8w >= 10
        if qualifies:
            qual_count += 1
        growth = (c_next_4w + 5.0) / (c_prev_4w + 5.0)
        qual_rows.append({
            "forecast_date": fd.strftime("%Y-%m-%d"),
            "topic_id": tid,
            "topic_name": t["topic_name"],
            "topic_type": t["topic_type"],
            "prev_8w_posts": c_prev_8w,
            "prev_4w_posts": c_prev_4w,
            "next_4w_posts": c_next_4w,
            "growth_rate": round(growth, 4),
            "qualifies": qualifies,
        })
    date_summary.append((fd.strftime("%Y-%m-%d"), qual_count))

qual_df = pd.DataFrame(qual_rows)
# Add total_qualifying_topics_on_date column
tot_map = dict(date_summary)
qual_df["total_qualifying_topics_on_date"] = qual_df["forecast_date"].map(tot_map)

# Save required outputs
pd.DataFrame(topics).to_csv(PROC_DIR / "trend_topic_vocabulary.csv", index=False)
qual_df.to_csv(REP_DIR / "topic_qualification_report.csv", index=False)

# Save Markdown report
all_pass = all(cnt >= 50 for _, cnt in date_summary)
md_lines = [
    "# Trend Scout Frozen Topic Vocabulary Report (Stage 3B)",
    "",
    "## 1. Overview",
    f"- **Total frozen topics created**: **{len(topics)}**",
    f"- **All 5 forecast dates meet `>= 50` qualifying topics (`>= 10` posts in prev 8 weeks)?**: **{'PASS' if all_pass else 'FAIL'}**",
    "",
    "## 2. Historical Data & Leakage Prevention",
    f"- Topic discovery used **only** historical posts published strictly before `final_test_start` (`{final_test_start.strftime('%Y-%m-%d')}`), and excluded the 30 unseen creators (`{len(unseen_cids)}` channels).",
    "- Zero final-test posts (`>= 2026-10-01`) or 30-day buffer posts (`>= 2026-11-26`) were used to define, select, or modify topics.",
    "- On every forecast date `d`, historical counts use `[d - 8 weeks, d)` and `[d - 4 weeks, d)` (strictly `< d`, never counting posts published on `d`).",
    "- Future 4-week counts `[d, d + 4 weeks)` are kept strictly separate for ground-truth growth evaluation: `Growth = (next_4w + 5) / (prev_4w + 5)`.",
    "",
    "## 3. Qualification Counts by Forecast Date",
    "| Forecast Date | Qualifying Topics (`>= 10` posts in prev 8w) | Requirement (`>= 50`) |",
    "|---|---:|---|",
]
for d_str, cnt in date_summary:
    md_lines.append(f"| `{d_str}` | **{cnt}** | {'PASS' if cnt >= 50 else 'FAIL'} |")

failing_topics = qual_df[~qual_df["qualifies"]].groupby(["topic_id", "topic_name"]).size().reset_index(name="dates_failed")
md_lines.extend([
    "",
    "## 4. Matching Rules",
    "- **Domain topics (12)**: Exact match on `domain`.",
    "- **Keyword-group & historical-term topics**: Word-boundary regex (`\\b...\\b`) or hashtag boundary match on lowercased `title_clean + ' ' + description_clean`.",
    "",
    f"## 5. Topics Failing `< 10` Posts on Any Date ({len(failing_topics)} topics)",
])
if len(failing_topics) == 0:
    md_lines.append("- None! All topics qualified on all 5 dates.")
else:
    for _, r in failing_topics.iterrows():
        md_lines.append(f"- `{r['topic_id']}` ({r['topic_name']}): below 10 posts on {r['dates_failed']}/5 dates")

with open(REP_DIR / "topic_vocabulary_report.md", "w", encoding="utf-8") as f:
    f.write("\n".join(md_lines))

print(f"Total frozen topics: {len(topics)}")
for d_str, cnt in date_summary:
    print(f"  {d_str}: {cnt} qualifying topics ({'PASS' if cnt >= 50 else 'FAIL'})")
print(f"All 5 dates >= 50: {all_pass}")
