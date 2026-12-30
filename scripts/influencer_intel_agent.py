import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "models" / "influencer_intel"


class InfluencerIntelAgent:
    """Standalone inference wrapper for the saved Influencer Intel model."""

    def __init__(self, model_dir: Path = MODEL_DIR):
        self.model_path = model_dir / "influencer_intel_model.joblib"
        self.config_path = model_dir / "model_config.json"
        self.pipeline = joblib.load(self.model_path)
        with open(self.config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.features = self.config["numeric_features"] + self.config["categorical_features"]
        self.q10_res = float(self.config["tuning_calibrated_interval_offsets"]["q10_residual"])
        self.q90_res = float(self.config["tuning_calibrated_interval_offsets"]["q90_residual"])

    def predict(
        self,
        creator_history: list[dict],
        prediction_date: str,
        domain: str,
        title: str,
        description: str | None = None,
        duration_seconds: float | None = None,
        min_history_posts: int = 10,
    ) -> dict:
        # 1. Validate prediction_date
        if not prediction_date or not isinstance(prediction_date, str):
            raise ValueError("Missing or invalid prediction_date: must be an ISO-8601 date string.")
        pred_dt = pd.to_datetime(prediction_date, utc=True, errors="coerce")
        if pd.isna(pred_dt):
            raise ValueError(f"Invalid prediction_date format: '{prediction_date}'.")

        # 2. Validate title and domain
        if not domain or not isinstance(domain, str):
            raise ValueError("Missing or invalid domain.")
        if not title or not isinstance(title, str) or not title.strip():
            raise ValueError("Missing or empty title.")

        # 3. Validate duration_seconds if provided
        if duration_seconds is not None:
            try:
                dur_val = float(duration_seconds)
            except (TypeError, ValueError):
                raise ValueError(f"Invalid duration_seconds: '{duration_seconds}' is not numeric.")
            if np.isnan(dur_val) or dur_val < 0:
                raise ValueError(f"Invalid duration_seconds: {dur_val} must be non-negative.")
        else:
            dur_val = np.nan

        # 4. Validate creator_history
        if not isinstance(creator_history, list) or len(creator_history) == 0:
            raise ValueError("Empty creator_history: at least 10 eligible earlier posts (or 3 in short-history mode) are required.")

        hist_rows = []
        cutoff = pred_dt - pd.Timedelta(days=7)
        for idx, item in enumerate(creator_history):
            if not isinstance(item, dict):
                raise ValueError(f"History entry {idx} must be a dict.")
            p_dt = pd.to_datetime(item.get("published_at"), utc=True, errors="coerce")
            if pd.isna(p_dt):
                raise ValueError(f"History entry {idx} has missing/invalid published_at.")
            try:
                v_val = float(item.get("views"))
                l_val = float(item.get("likes"))
            except (TypeError, ValueError):
                raise ValueError(f"History entry {idx} has invalid non-numeric views or likes.")
            if np.isnan(v_val) or np.isnan(l_val) or v_val < 0 or l_val < 0:
                raise ValueError(f"History entry {idx} has negative or NaN views/likes.")

            raw_c = item.get("comments")
            if raw_c is None or (isinstance(raw_c, float) and np.isnan(raw_c)):
                c_val = np.nan
            else:
                try:
                    c_val = float(raw_c)
                except (TypeError, ValueError):
                    raise ValueError(f"History entry {idx} has invalid non-numeric comments.")
                if c_val < 0:
                    raise ValueError(f"History entry {idx} has negative comments.")

            if p_dt <= cutoff:
                hist_rows.append({"published_dt": p_dt, "views": v_val, "likes": l_val, "comments": c_val})

        if len(hist_rows) < min_history_posts:
            raise ValueError(
                f"Insufficient eligible history: found {len(hist_rows)} posts published >=7 days before {prediction_date}, "
                f"but at least {min_history_posts} are required."
            )

        hist_df = pd.DataFrame(hist_rows).sort_values("published_dt").iloc[-min_history_posts:].reset_index(drop=True)
        v = hist_df["views"].values
        l = hist_df["likes"].values
        c = hist_df["comments"].values

        usual_views = float(np.median(v))
        mean_v = float(np.mean(v))
        std_log_v = float(np.std(np.log1p(v))) if len(v) > 1 else 0.0
        latest_3_v = v[-3:] if len(v) >= 3 else v
        trend_3_vs_10 = float(np.log((float(np.median(latest_3_v)) + 1.0) / (usual_views + 1.0)))

        valid_v = v > 0
        like_rates = np.where(valid_v, (l / np.where(valid_v, v, 1.0)) * 100.0, np.nan)
        med_like_rate = float(np.nanmedian(like_rates)) if np.any(~np.isnan(like_rates)) else np.nan
        valid_eng = valid_v & (~np.isnan(c))
        eng_rates = np.where(valid_eng, ((l + np.where(valid_eng, c, 0.0)) / np.where(valid_eng, v, 1.0)) * 100.0, np.nan)
        med_eng_rate = float(np.nanmedian(eng_rates)) if np.any(~np.isnan(eng_rates)) else np.nan

        days_since_prev = float((pred_dt - hist_df["published_dt"].iloc[-1]).total_seconds() / 86400.0)
        span_days = float((hist_df["published_dt"].iloc[-1] - hist_df["published_dt"].iloc[0]).total_seconds() / 86400.0)
        upload_freq_wk = float((len(hist_df) / max(span_days, 1.0)) * 7.0)

        desc_missing = 1 if (description is None or not str(description).strip()) else 0
        desc_clean = "" if desc_missing else " ".join(str(description).strip().lower().split())
        title_clean = " ".join(title.strip().lower().split())

        row = {
            "duration_seconds": dur_val,
            "title_length": len(title_clean),
            "title_word_count": len(title_clean.split()),
            "description_missing": desc_missing,
            "description_length": np.nan if desc_missing else len(desc_clean),
            "description_word_count": np.nan if desc_missing else len(desc_clean.split()),
            "publication_month": pred_dt.month,
            "publication_hour": pred_dt.hour,
            "hist_log_median_views": float(np.log1p(usual_views)),
            "hist_log_mean_views": float(np.log1p(mean_v)),
            "hist_log_std_views": std_log_v,
            "hist_trend_3_vs_10": trend_3_vs_10,
            "hist_median_like_rate": med_like_rate,
            "hist_median_engagement_rate": med_eng_rate,
            "hist_days_since_prev_post": days_since_prev,
            "hist_upload_freq_per_week": upload_freq_wk,
            "domain": domain,
            "publication_weekday": pred_dt.day_name(),
        }

        X = pd.DataFrame([row])[self.features]
        pred_target = float(self.pipeline.predict(X)[0])
        low_target = pred_target + self.q10_res
        high_target = pred_target + self.q90_res

        def target_to_views(t: float) -> float:
            return float(max(0.0, (usual_views + 1.0) * np.exp(t) - 1.0))

        expected_views = target_to_views(pred_target)
        low_views = target_to_views(low_target)
        high_views = target_to_views(high_target)

        direction = "above" if pred_target > 0.02 else ("below" if pred_target < -0.02 else "in line with")
        explanation = (
            f"Predicted relative performance {pred_target:+.4f} ({direction} usual median of {usual_views:,.0f} views; "
            f"expected {expected_views:,.0f} views, 80% range [{low_views:,.0f}, {high_views:,.0f}])."
        )

        return {
            "predicted_target": round(pred_target, 6),
            "low_80_target": round(low_target, 6),
            "high_80_target": round(high_target, 6),
            "usual_views": usual_views,
            "expected_views": round(expected_views, 2),
            "low_80_views": round(low_views, 2),
            "high_80_views": round(high_views, 2),
            "eligible_history_used": len(hist_df),
            "explanation": explanation,
        }
