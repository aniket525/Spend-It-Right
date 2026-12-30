import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def compute_creator_trust_features(
    posts_df: pd.DataFrame,
    prediction_date: str | pd.Timestamp | None = None,
    content_clf=None,
    confidence_threshold: float | None = None,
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
    confident_count = None
    abstained_count = 0
    classification_coverage = None
    recent_confident_count = None
    earlier_confident_count = None
    classification_status = "disabled"

    if content_clf is not None and n >= 10:
        all_probs = content_clf.predict_proba(texts)
        if confidence_threshold is not None:
            max_p = all_probs.max(axis=1)
            conf_mask = max_p >= float(confidence_threshold)
            confident_count = int(conf_mask.sum())
            abstained_count = int(n - confident_count)
            classification_coverage = float(confident_count / n) if n > 0 else 0.0
            earlier_mask = conf_mask[:-5]
            last5_mask = conf_mask[-5:]
            earlier_confident_count = int(earlier_mask.sum())
            recent_confident_count = int(last5_mask.sum())
            if earlier_confident_count >= 3 and recent_confident_count >= 2:
                earlier_probs = all_probs[:-5][earlier_mask].mean(axis=0)
                last5_probs = all_probs[-5:][last5_mask].mean(axis=0)
                denom_p = (np.linalg.norm(earlier_probs) * np.linalg.norm(last5_probs))
                dom_sim = float(np.dot(earlier_probs, last5_probs) / denom_p) if denom_p > 0 else 1.0
                domain_shift_score = 1.0 - dom_sim
                classification_status = "sufficient_confident_predictions"
            else:
                # Do NOT fabricate a 0.0 (safe) or high (penalty) domain shift when evidence is insufficient
                domain_shift_score = None
                classification_status = "insufficient_confident_predictions"
        else:
            earlier_probs = all_probs[:-5].mean(axis=0)
            last5_probs = all_probs[-5:].mean(axis=0)
            denom_p = (np.linalg.norm(earlier_probs) * np.linalg.norm(last5_probs))
            dom_sim = float(np.dot(earlier_probs, last5_probs) / denom_p) if denom_p > 0 else 1.0
            domain_shift_score = 1.0 - dom_sim
            confident_count = n
            abstained_count = 0
            classification_coverage = 1.0
            earlier_confident_count = n - 5
            recent_confident_count = 5
            classification_status = "full_coverage_no_abstention"
    else:
        domain_shift_score = 0.0
        classification_status = "insufficient_history_for_classifier"

    # 4. Engagement consistency & distribution signals (strictly causal)
    valid_v = views > 0
    like_rates = likes[valid_v] / views[valid_v] if valid_v.any() else np.array([0.0], dtype=float)
    median_like_rate = float(np.median(like_rates))
    max_like_rate = float(np.max(like_rates))
    like_rate_cv = float(np.std(like_rates) / max(np.mean(like_rates), 1e-6))

    # Optional comment count distribution (never convert missing comments into zero!)
    comment_count_cv = None
    comment_unique_ratio = None
    mean_comments = None
    if "comments" in df.columns:
        c_num = pd.to_numeric(df["comments"], errors="coerce").dropna().values.astype(float)
        c_num = c_num[np.isfinite(c_num) & (c_num >= 0)]
        if len(c_num) >= 6:
            mean_comments = float(np.mean(c_num))
            comment_unique_ratio = float(len(np.unique(c_num)) / len(c_num))
            if mean_comments > 0:
                comment_count_cv = float(np.std(c_num) / mean_comments)

    return {
        "n_posts": n,
        "baseline_max_jump": baseline_max_jump,
        "spike_log_ratio": spike_log_ratio,
        "gap_ratio": gap_ratio,
        "max_gap_fraction": max_gap_fraction,
        "topic_shift_distance": topic_shift_distance,
        "domain_shift_score": domain_shift_score,
        "like_rate_cv": like_rate_cv,
        "median_like_rate": median_like_rate,
        "max_like_rate": max_like_rate,
        "comment_count_cv": comment_count_cv,
        "comment_unique_ratio": comment_unique_ratio,
        "mean_comments": mean_comments,
        "confident_count": confident_count,
        "abstained_count": abstained_count,
        "classification_coverage": classification_coverage,
        "earlier_confident_count": earlier_confident_count,
        "recent_confident_count": recent_confident_count,
        "classification_status": classification_status,
    }
