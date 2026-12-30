import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def compute_creator_trust_features(
    posts_df: pd.DataFrame,
    prediction_date: str | pd.Timestamp | None = None,
    content_clf=None,
) -> dict:
    """
    Compute strictly causal creator trust features from posts published < prediction_date.
    Does NOT use future posts or subscriber count.
    """
    df = posts_df.copy()
    df["published_dt"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["published_dt"]).sort_values("published_dt").reset_index(drop=True)

    if prediction_date is not None:
        pred_dt = pd.to_datetime(prediction_date, utc=True)
        df = df[df["published_dt"] < pred_dt].reset_index(drop=True)

    n = len(df)
    if n < 6:
        raise ValueError(f"Insufficient history ({n} posts) for trust assessment; need >= 6 posts.")

    views = pd.to_numeric(df["views"], errors="coerce").fillna(0).values.astype(float)
    likes = pd.to_numeric(df["likes"], errors="coerce").fillna(0).values.astype(float)
    dates = df["published_dt"].tolist()

    # 1. Spike / Jump features
    med_views = float(np.median(views))
    denom = max(med_views, 1.0)
    ratios = views / denom

    # Competition baseline jump: two posts in a row, min(v[i]/usual, v[i+1]/usual)
    pair_jumps = [min(ratios[i], ratios[i + 1]) for i in range(n - 1)]
    baseline_max_jump = float(max(pair_jumps)) if pair_jumps else 1.0

    # 2-week window min-ratio (sensitive to multiplying EVERY post in a 2-week window by 5)
    max_2w_min_ratio = 1.0
    for i in range(n):
        w_end = dates[i] + pd.Timedelta(days=14)
        win_idx = [j for j in range(i, n) if dates[j] <= w_end]
        if len(win_idx) >= 2:
            win_min_ratio = float(np.min(ratios[win_idx]))
            if win_min_ratio > max_2w_min_ratio:
                max_2w_min_ratio = win_min_ratio

    spike_log_ratio = float(np.log1p(max_2w_min_ratio))

    # 2. Continuous gap / deletion features
    gaps_days = [(dates[i + 1] - dates[i]).total_seconds() / 86400.0 for i in range(n - 1)]
    p75_gap = float(np.percentile(gaps_days, 75)) if gaps_days else 1.0
    max_gap = float(max(gaps_days)) if gaps_days else 0.0
    total_span = max((dates[-1] - dates[0]).total_seconds() / 86400.0, 1.0)
    gap_ratio = max_gap / max(p75_gap, 0.25)
    max_gap_fraction = max_gap / total_span

    # 3. Topic shift (last 5 posts vs earlier posts)
    titles = df["title"].fillna("").astype(str)
    descs = df["description"].fillna("").astype(str) if "description" in df.columns else pd.Series([""] * n)
    texts = (titles + " " + descs).str.lower().tolist()

    earlier_text = " ".join(texts[:-5])
    last5_text = " ".join(texts[-5:])
    if earlier_text.strip() and last5_text.strip():
        vec = TfidfVectorizer(max_features=500, stop_words="english")
        try:
            mat = vec.fit_transform([earlier_text, last5_text])
            sim = float(cosine_similarity(mat[0:1], mat[1:2])[0, 0])
        except ValueError:
            sim = 0.0
    else:
        sim = 0.0
    topic_shift_distance = 1.0 - sim

    # Supervised domain-shift probability using training-only content classifier
    if content_clf is not None and n >= 10:
        earlier_probs = content_clf.predict_proba(texts[:-5]).mean(axis=0)
        last5_probs = content_clf.predict_proba(texts[-5:]).mean(axis=0)
        denom_p = (np.linalg.norm(earlier_probs) * np.linalg.norm(last5_probs))
        dom_sim = float(np.dot(earlier_probs, last5_probs) / denom_p) if denom_p > 0 else 1.0
        domain_shift_score = 1.0 - dom_sim
    else:
        domain_shift_score = 0.0

    # 4. Engagement consistency (like/view ratio std)
    valid_v = views > 0
    like_rates = np.where(valid_v, likes / np.where(valid_v, views, 1.0), 0.0)
    like_rate_cv = float(np.std(like_rates) / max(np.mean(like_rates), 1e-6))

    return {
        "n_posts": n,
        "baseline_max_jump": baseline_max_jump,
        "spike_log_ratio": spike_log_ratio,
        "gap_ratio": gap_ratio,
        "max_gap_fraction": max_gap_fraction,
        "topic_shift_distance": topic_shift_distance,
        "domain_shift_score": domain_shift_score,
        "like_rate_cv": like_rate_cv,
    }
