import json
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

    def __init__(self, model_dir: Path = MODEL_DIR, videos_path: Path = PROC_DIR / "processed_videos.csv"):
        with open(model_dir / "model_config.json", "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.topics_df = load_frozen_topics(model_dir / "frozen_topics.csv")
        self.selected_model = self.config["selected_model"]
        self.min_prev_8w = int(self.config["min_prev_8w_posts"])

        self.videos = pd.read_csv(videos_path)
        self.videos["published_dt"] = pd.to_datetime(self.videos["published_at"], utc=True, errors="coerce")
        self.topic_hits = build_topic_hit_matrix(self.videos, self.topics_df)

        ridge_path = model_dir / "trend_scout_ridge_model.joblib"
        self.ridge_model = joblib.load(ridge_path) if ridge_path.exists() else None

    def predict(self, prediction_date: str, top_k: int = 10) -> dict:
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

        eligible_rows = []
        for _, trow in self.topics_df.iterrows():
            tid = trow["topic_id"]
            hits = self.topic_hits[tid]

            c_prev_4w = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=4)) & (pub < pred_dt)).sum())
            c_prev_4w_8w = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=8)) & (pub < pred_dt - pd.Timedelta(weeks=4))).sum())
            c_prev_8w = c_prev_4w + c_prev_4w_8w

            if c_prev_8w < self.min_prev_8w:
                continue

            hist_topic_mask = hits & hist_mask_all
            earliest = pub[hist_topic_mask].min()
            span_weeks = max(4.0, (pred_dt - earliest).total_seconds() / (86400.0 * 7.0))
            hist_4w_avg = float(hist_topic_mask.sum()) / (span_weeks / 4.0)

            if self.selected_model == "HistoricalAverage":
                pred_growth = (hist_4w_avg + 5.0) / (c_prev_4w + 5.0)
            elif self.selected_model == "MovingAverage":
                ma_4w = 0.65 * c_prev_4w + 0.35 * (c_prev_8w / 2.0)
                pred_growth = (ma_4w + 5.0) / (c_prev_4w + 5.0)
            else:
                pred_growth = (hist_4w_avg + 5.0) / (c_prev_4w + 5.0)

            explanation = (
                f"{trow['topic_name']} had {c_prev_4w} posts in prev 4w ({c_prev_8w} in prev 8w) "
                f"vs historical 4w avg {hist_4w_avg:.1f}; predicted growth {pred_growth:.3f}."
            )
            eligible_rows.append({
                "topic_id": tid,
                "topic_name": trow["topic_name"],
                "topic_type": trow["topic_type"],
                "prev_4w_posts": c_prev_4w,
                "prev_8w_posts": c_prev_8w,
                "hist_4w_avg": round(hist_4w_avg, 2),
                "predicted_growth": round(float(pred_growth), 4),
                "explanation": explanation,
            })

        if not eligible_rows:
            raise ValueError(f"No topics met >= {self.min_prev_8w} posts in prev 8 weeks before {prediction_date}.")

        ranked = sorted(eligible_rows, key=lambda r: r["predicted_growth"], reverse=True)
        return {
            "prediction_date": pred_dt.isoformat(),
            "selected_model": self.selected_model,
            "eligible_topic_count": len(ranked),
            "top_10_topics": ranked[:top_k],
            "all_eligible_topics": ranked,
        }


if __name__ == "__main__":
    agent = TrendScoutAgent()
    out = agent.predict("2026-10-01T00:00:00Z")
    print(f"Smoke test on 2026-10-01 | model={out['selected_model']} | eligible={out['eligible_topic_count']}")
    for i, t in enumerate(out["top_10_topics"][:5], start=1):
        print(f"  {i}. {t['topic_name']} (pred_growth={t['predicted_growth']}, prev_4w={t['prev_4w_posts']}, prev_8w={t['prev_8w_posts']})")
