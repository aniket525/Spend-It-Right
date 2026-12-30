import json
import os
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "trend_scout"
PROC_DIR = BASE_DIR / "data" / "processed"


class TrendScoutAgent:
    """Standalone Trend Scout inference wrapper (strictly causal: uses only posts < prediction_date)."""

    def __init__(
        self,
        model_dir: Path = MODEL_DIR,
        videos_path: Path = PROC_DIR / "processed_videos.csv",
        use_p2: bool | None = None,
    ):
        with open(model_dir / "model_config.json", "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.topics_df = load_frozen_topics(model_dir / "frozen_topics.csv")
        self.selected_model = self.config["selected_model"]
        self.min_prev_8w = int(self.config["min_prev_8w_posts"])

        self.videos = pd.read_csv(videos_path)
        self.videos["published_dt"] = pd.to_datetime(self.videos["published_at"], utc=True, errors="coerce")
        self.topic_hits = build_topic_hit_matrix(self.videos, self.topics_df)

        if use_p2 is None:
            use_p2 = os.getenv("TREND_SCOUT_P2_ENABLED", "false").lower() == "true"
        self.use_p2 = bool(use_p2)

        p2_cfg = self.config.get("p2_share_of_posts_config", {})
        self.p2_n_buckets = int(p2_cfg.get("n_buckets", 6))
        self.p2_alpha = float(p2_cfg.get("alpha", 0.55))
        self.exp_smoothing_alpha = float(self.config.get("exp_smoothing_alpha", 0.4))
        self.trend_scout_mode = "p2_6b_share_of_posts" if self.use_p2 else "p1_3b_raw"

        ridge_path = model_dir / "trend_scout_ridge_model.joblib"
        # Only load the Ridge artifact when Ridge is actually the selected model
        if self.selected_model == "Ridge" and ridge_path.exists():
            self.ridge_model = joblib.load(ridge_path)
            self.unused_artifacts = []
        else:
            self.ridge_model = None
            self.unused_artifacts = (
                ["trend_scout_ridge_model.joblib (retained on disk; not selected by tuning)"]
                if ridge_path.exists()
                else []
            )

    def predict(self, prediction_date: str, top_k: int = 10, exclude_noise_topics: bool = False) -> dict:
        if not prediction_date or not isinstance(prediction_date, str):
            raise ValueError("Missing or invalid prediction_date.")
        pred_dt = pd.to_datetime(prediction_date, utc=True, errors="coerce")
        if pd.isna(pred_dt):
            raise ValueError(f"Invalid prediction_date format: '{prediction_date}'.")

        # Strictly filter to historical posts published before prediction_date
        pub = self.videos["published_dt"]
        hist_mask_all = pub < pred_dt
        if not hist_mask_all.any():
            raise ValueError(f"No historical posts found before {prediction_date}.")

        # Precompute P2 chronological 4-week buckets strictly < pred_dt (index 0 = most recent)
        if self.use_p2:
            p2_masks = [
                ((pub >= pred_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub < pred_dt - pd.Timedelta(weeks=4 * i)))
                for i in range(self.p2_n_buckets)
            ]
            p2_bucket_posts = [int(m.sum()) for m in p2_masks]
            p2_recent_posts = p2_bucket_posts[0] if p2_bucket_posts else 0
        else:
            p2_masks = []
            p2_bucket_posts = []
            p2_recent_posts = 0

        eligible_rows = []
        noise_count = 0
        for _, trow in self.topics_df.iterrows():
            is_noise = str(trow["topic_type"]) == "historical_term"
            if exclude_noise_topics and is_noise:
                continue

            tid = trow["topic_id"]
            hits = self.topic_hits[tid]

            c_prev_4w = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=4)) & (pub < pred_dt)).sum())
            c_prev_4w_8w = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=8)) & (pub < pred_dt - pd.Timedelta(weeks=4))).sum())
            c_prev_8w_12w = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=12)) & (pub < pred_dt - pd.Timedelta(weeks=8))).sum())
            c_prev_8w = c_prev_4w + c_prev_4w_8w

            if c_prev_8w < self.min_prev_8w:
                continue

            hist_topic_mask = hits & hist_mask_all
            earliest = pub[hist_topic_mask].min()
            span_weeks = max(4.0, (pred_dt - earliest).total_seconds() / (86400.0 * 7.0))
            hist_4w_avg = float(hist_topic_mask.sum()) / (span_weeks / 4.0)

            buckets_used = 3
            alpha_used = self.exp_smoothing_alpha
            normalization_used = "none"

            if self.use_p2:
                # Strictly chronological oldest -> newest ExpSmoothing over share_of_posts
                # Exclude zero-coverage buckets (never treat missing coverage as zero activity)
                alpha_used = self.p2_alpha
                normalization_used = "share_of_posts"
                shares = []
                for i in range(self.p2_n_buckets - 1, -1, -1):
                    denom = p2_bucket_posts[i]
                    if denom <= 0:
                        continue
                    ci = float((hits & p2_masks[i]).sum())
                    shares.append(ci / float(denom))
                buckets_used = len(shares)
                if not shares or p2_recent_posts <= 0:
                    pred_growth = 1.0
                    basis_label = "safe flat fallback (no non-empty recent bucket)"
                else:
                    level = float(shares[0])
                    for val in shares[1:]:
                        level = alpha_used * float(val) + (1.0 - alpha_used) * level
                    expected_next = level * float(p2_recent_posts)
                    pred_growth = (expected_next + 5.0) / (c_prev_4w + 5.0)
                    basis_label = f"6b share_of_posts expected {expected_next:.1f} ({buckets_used} buckets, alpha={alpha_used})"
            elif self.selected_model == "ExpSmoothing":
                a = self.exp_smoothing_alpha
                level = float(c_prev_8w_12w)
                level = a * c_prev_4w_8w + (1.0 - a) * level
                level = a * c_prev_4w + (1.0 - a) * level
                pred_growth = (level + 5.0) / (c_prev_4w + 5.0)
                basis_label = f"smoothed 4w level {level:.1f}"
            elif self.selected_model == "MovingAverage":
                ma_4w = 0.65 * c_prev_4w + 0.35 * (c_prev_8w / 2.0)
                pred_growth = (ma_4w + 5.0) / (c_prev_4w + 5.0)
                basis_label = f"moving avg 4w {ma_4w:.1f}"
            else:
                pred_growth = (hist_4w_avg + 5.0) / (c_prev_4w + 5.0)
                basis_label = f"historical 4w avg {hist_4w_avg:.1f}"

            if pred_growth > 1.02:
                trend_direction = "rising"
            elif pred_growth < 0.98:
                trend_direction = "declining"
            else:
                trend_direction = "stable"

            if is_noise:
                noise_count += 1

            explanation = (
                f"{trow['topic_name']} had {c_prev_4w} posts in prev 4w ({c_prev_8w} in prev 8w) "
                f"vs {basis_label}; predicted growth {pred_growth:.3f} ({trend_direction})."
            )
            if is_noise:
                explanation += " [Note: boilerplate historical_term token from descriptions.]"

            eligible_rows.append({
                "topic_id": tid,
                "topic_name": trow["topic_name"],
                "topic_type": trow["topic_type"],
                "prev_4w_posts": c_prev_4w,
                "prev_8w_posts": c_prev_8w,
                "prev_8w_12w_posts": c_prev_8w_12w,
                "hist_4w_avg": round(hist_4w_avg, 2),
                "predicted_growth": round(float(pred_growth), 4),
                "trend_direction": trend_direction,
                "is_noise_topic": is_noise,
                "noise_reason": "boilerplate_historical_term" if is_noise else None,
                "buckets_used": buckets_used,
                "normalization": normalization_used,
                "alpha_used": alpha_used,
                "explanation": explanation,
            })

        if not eligible_rows:
            raise ValueError(f"No topics met >= {self.min_prev_8w} posts in prev 8 weeks before {prediction_date}.")

        ranked = sorted(eligible_rows, key=lambda r: r["predicted_growth"], reverse=True)
        n_rising = sum(1 for r in ranked if r["trend_direction"] == "rising")
        n_stable = sum(1 for r in ranked if r["trend_direction"] == "stable")
        n_declining = sum(1 for r in ranked if r["trend_direction"] == "declining")
        return {
            "prediction_date": pred_dt.isoformat(),
            "selected_model": self.selected_model,
            "trend_scout_mode": self.trend_scout_mode,
            "normalization": "share_of_posts" if self.use_p2 else "none",
            "alpha_used": self.p2_alpha if self.use_p2 else self.exp_smoothing_alpha,
            "eligible_topic_count": len(ranked),
            "rising_topic_count": n_rising,
            "stable_topic_count": n_stable,
            "declining_topic_count": n_declining,
            "noise_topic_count": noise_count,
            "unused_artifacts": self.unused_artifacts,
            "top_10_topics": ranked[:top_k],
            "all_eligible_topics": ranked,
        }


if __name__ == "__main__":
    agent = TrendScoutAgent()
    out = agent.predict("2026-10-01T00:00:00Z")
    print(f"Smoke test on 2026-10-01 | model={out['selected_model']} | eligible={out['eligible_topic_count']}")
    for i, t in enumerate(out["top_10_topics"][:5], start=1):
        print(f"  {i}. {t['topic_name']} (pred_growth={t['predicted_growth']}, prev_4w={t['prev_4w_posts']}, prev_8w={t['prev_8w_posts']})")
