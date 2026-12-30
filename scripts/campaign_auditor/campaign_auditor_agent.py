import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import compute_creator_trust_features

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"


class CampaignAuditorAgent:
    """
    Standalone Campaign Auditor agent.
    Produces two independent outputs:
      A. Trust Assessment (anomaly detection on causal post history < prediction_date)
      B. Campaign Suitability (content relevance & avoid-list check against brief)
    """

    def __init__(self, model_dir: Path = MODEL_DIR):
        with open(model_dir / "auditor_config.json", "r", encoding="utf-8") as f:
            self.config = json.load(f)
        with open(model_dir / "trust_scaler_stats.json", "r", encoding="utf-8") as f:
            self.scaler_stats = json.load(f)
        self.content_clf = joblib.load(model_dir / "content_classifier.joblib")
        self.trust_cols = self.config["trust_features"]
        self.selected_method = self.config["selected_anomaly_method"]

    def audit(
        self,
        creator_info: dict,
        post_history: list[dict],
        campaign_brief: dict,
        prediction_date: str,
    ) -> dict:
        if not prediction_date or not isinstance(prediction_date, str):
            raise ValueError("Missing or invalid prediction_date.")
        pred_dt = pd.to_datetime(prediction_date, utc=True, errors="coerce")
        if pd.isna(pred_dt):
            raise ValueError(f"Invalid prediction_date: '{prediction_date}'.")

        if not isinstance(campaign_brief, dict):
            raise ValueError("Invalid campaign_brief: expected a dictionary with 'topics' and optional 'avoid' keys.")

        if not isinstance(post_history, list) or len(post_history) == 0:
            raise ValueError("Empty post_history: cannot audit creator without historical posts.")

        for idx, item in enumerate(post_history):
            if not isinstance(item, dict):
                raise ValueError(f"History entry {idx} must be a dictionary.")
            for req_col in ("views", "likes"):
                raw_val = item.get(req_col)
                if raw_val is None or isinstance(raw_val, bool):
                    raise ValueError(f"History entry {idx} has missing or invalid {req_col}: {raw_val!r}.")
                try:
                    num_val = float(raw_val)
                except (TypeError, ValueError):
                    raise ValueError(f"History entry {idx} has non-numeric {req_col}: {raw_val!r}.")
                if np.isnan(num_val) or num_val < 0:
                    raise ValueError(f"History entry {idx} has negative or NaN {req_col}: {raw_val!r}.")

            raw_c = item.get("comments")
            if raw_c is not None and not (isinstance(raw_c, float) and np.isnan(raw_c)):
                if isinstance(raw_c, bool):
                    raise ValueError(f"History entry {idx} has invalid comments: {raw_c!r}.")
                try:
                    c_val = float(raw_c)
                except (TypeError, ValueError):
                    raise ValueError(f"History entry {idx} has non-numeric comments: {raw_c!r}.")
                if not np.isnan(c_val) and c_val < 0:
                    raise ValueError(f"History entry {idx} has negative comments: {raw_c!r}.")

        df = pd.DataFrame(post_history)
        df["published_dt"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
        df = df.dropna(subset=["published_dt"])
        df = df[df["published_dt"] < pred_dt].sort_values("published_dt").reset_index(drop=True)

        if len(df) < 6:
            raise ValueError(f"Insufficient causal history (< {prediction_date}): {len(df)} posts (need >= 6).")

        # A. TRUST ASSESSMENT
        feats = compute_creator_trust_features(df, prediction_date=pred_dt, content_clf=self.content_clf)
        z = {
            col: (feats[col] - self.scaler_stats[col]["median"]) / self.scaler_stats[col]["iqr"]
            for col in self.trust_cols
        }
        z_spike = max(0.0, z["spike_log_ratio"])
        z_gap = max(0.0, 0.7 * z["gap_ratio"] + 0.3 * z["max_gap_fraction"])
        z_topic = max(0.0, 0.3 * z["topic_shift_distance"] + 0.7 * z["domain_shift_score"])
        composite_anomaly = max(z_spike, z_gap, z_topic) + 0.25 * (z_spike + z_gap + z_topic)
        trust_score = float(np.clip(100.0 * np.exp(-0.25 * composite_anomaly), 0.0, 100.0))

        anomalies = []
        if z_spike > 2.0:
            anomalies.append(f"Sudden 2-week view spike (z={z_spike:.2f})")
        if z_gap > 2.0:
            anomalies.append(f"Large continuous posting gap (gap_ratio={feats['gap_ratio']:.2f}, z={z_gap:.2f})")
        if z_topic > 2.0:
            anomalies.append(f"Recent 5-post topic/domain shift (domain_shift={feats['domain_shift_score']:.2f}, z={z_topic:.2f})")

        trust_category = "HIGH_TRUST" if trust_score >= 65 else ("MODERATE_TRUST" if trust_score >= 35 else "LOW_TRUST")
        confidence = "HIGH" if len(df) >= 20 else "MODERATE"

        # B. CAMPAIGN SUITABILITY (independent of trust)
        brief_topics = [t.strip().lower() for t in campaign_brief.get("topics", []) if str(t).strip()]
        avoid_terms = [a.strip().lower() for a in campaign_brief.get("avoid", []) if str(a).strip()]
        creator_dom = str(creator_info.get("domain", "")).strip().lower()

        titles = df["title"].fillna("").astype(str)
        descs = df["description"].fillna("").astype(str) if "description" in df.columns else pd.Series([""] * len(df))
        texts = (titles + " " + descs).str.lower()
        all_text = " ".join(texts.tolist())

        # Predicted dominant domain from causal history
        pred_doms = self.content_clf.predict(texts.tolist())
        dominant_pred_dom = pd.Series(pred_doms).mode().iloc[0]

        topic_matches = [t for t in brief_topics if t in creator_dom or t in dominant_pred_dom.lower() or t in all_text]
        avoid_hits = [a for a in avoid_terms if a in all_text]

        suitable = (len(topic_matches) > 0) and (len(avoid_hits) == 0)
        suitability_reasons = []
        if topic_matches:
            suitability_reasons.append(f"Matches brief topics: {topic_matches}")
        else:
            suitability_reasons.append(f"No match to brief topics {brief_topics} (creator domain='{creator_dom}', classified='{dominant_pred_dom}')")
        if avoid_hits:
            suitability_reasons.append(f"Triggered brief avoid terms: {avoid_hits}")

        return {
            "creator_name": creator_info.get("creator_name", "Unknown"),
            "prediction_date": pred_dt.isoformat(),
            "posts_audited": len(df),
            "trust_assessment": {
                "trust_score": round(trust_score, 2),
                "trust_category": trust_category,
                "composite_anomaly_score": round(float(composite_anomaly), 4),
                "anomalies_detected": anomalies if anomalies else ["None"],
                "confidence": confidence,
                "evidence": {
                    "z_spike": round(z_spike, 3),
                    "z_gap": round(z_gap, 3),
                    "z_topic_shift": round(z_topic, 3),
                },
            },
            "campaign_suitability": {
                "is_suitable": suitable,
                "classified_domain": dominant_pred_dom,
                "topic_matches": topic_matches,
                "avoid_hits": avoid_hits,
                "reasons": suitability_reasons,
            },
        }


if __name__ == "__main__":
    agent = CampaignAuditorAgent()
    vdf = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    cdf = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    sample_c = cdf.iloc[0].to_dict()
    sample_h = vdf[vdf["channel_id"] == sample_c["channel_id"]].to_dict(orient="records")
    res = agent.audit(
        creator_info=sample_c,
        post_history=sample_h,
        campaign_brief={"topics": ["technology", "smartphone", "review"], "avoid": ["gambling"]},
        prediction_date="2026-12-01T00:00:00Z",
    )
    print(json.dumps(res, indent=2))
