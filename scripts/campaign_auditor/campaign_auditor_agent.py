import json
import os
import re
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import compute_creator_trust_features

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"


def _term_matches(term: str, text: str) -> bool:
    """Match a keyword or multi-word phrase using word boundaries (no substring false positives)."""
    t = str(term).strip().lower()
    if not t:
        return False
    return re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text) is not None


class CampaignAuditorAgent:
    """
    Standalone Campaign Auditor agent.
    Produces two independent outputs:
      A. Trust Assessment (multi-signal anomaly detection on causal post history < prediction_date)
      B. Campaign Suitability (token-boundary content relevance & avoid-list check against brief)
    """

    def __init__(self, model_dir: Path = MODEL_DIR, use_p2: bool | None = None, confidence_threshold: float = 0.30):
        with open(model_dir / "auditor_config.json", "r", encoding="utf-8") as f:
            self.config = json.load(f)
        with open(model_dir / "trust_scaler_stats.json", "r", encoding="utf-8") as f:
            self.scaler_stats = json.load(f)

        if use_p2 is None:
            use_p2 = os.getenv("CAMPAIGN_AUDITOR_P2_ENABLED", "false").lower() == "true"

        p2_clf_path = model_dir / "content_classifier_p2.joblib"
        p1_clf_path = model_dir / "content_classifier_p1.joblib"
        if use_p2 and p2_clf_path.exists():
            clf_path = p2_clf_path
            self.classifier_mode = "p2_abstention"
            self.confidence_threshold: float | None = float(confidence_threshold)
        else:
            clf_path = p1_clf_path if p1_clf_path.exists() else (model_dir / "content_classifier.joblib")
            self.classifier_mode = "p1_default"
            self.confidence_threshold = None

        self.content_clf = joblib.load(clf_path)
        self.content_clf_name = clf_path.name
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
        feats = compute_creator_trust_features(
            df,
            prediction_date=pred_dt,
            content_clf=self.content_clf,
            confidence_threshold=self.confidence_threshold,
        )
        z = {}
        for col in self.trust_cols:
            val = feats.get(col)
            if val is None:
                z[col] = None
            else:
                z[col] = (val - self.scaler_stats[col]["median"]) / self.scaler_stats[col]["iqr"]
        z_spike = max(0.0, z["spike_log_ratio"])
        z_gap = max(0.0, 0.7 * z["gap_ratio"] + 0.3 * z["max_gap_fraction"])
        # When P2 abstains on too many recent/earlier videos, do NOT apply a misleading domain-shift penalty
        if feats.get("domain_shift_score") is None or z.get("domain_shift_score") is None:
            z_topic = None
            z_topic_calc = 0.0
        else:
            z_topic_calc = max(0.0, 0.3 * z["topic_shift_distance"] + 0.7 * z["domain_shift_score"])
            z_topic = z_topic_calc
        z_like_cv = max(0.0, z["like_rate_cv"])

        # High-precision engagement-integrity signals calibrated strictly above training 99th pct
        # (median_like_rate p99 = 0.093, max_like_rate p99 = 0.192, comment_cv p05 = 0.517)
        med_lr = float(feats["median_like_rate"])
        max_lr = float(feats["max_like_rate"])
        c_cv = feats.get("comment_count_cv")
        c_uniq = feats.get("comment_unique_ratio")
        c_mean = feats.get("mean_comments")

        z_eng = 0.0
        anomalies = []
        if z_spike > 1.5:
            anomalies.append(f"Sudden 2-week view spike (z={z_spike:.2f})")
        if z_gap > 1.8:
            anomalies.append(f"Large continuous posting gap (gap_ratio={feats['gap_ratio']:.2f}, z={z_gap:.2f})")
        if z_topic is not None and z_topic > 2.0:
            anomalies.append(f"Recent 5-post topic/domain shift (domain_shift={feats['domain_shift_score']:.2f}, z={z_topic:.2f})")

        # Inflated like-to-view engagement ratio (far above training 99th percentile)
        if med_lr > 0.25 or max_lr > 0.45:
            ratio_sev = max((med_lr - 0.15) / 0.10, (max_lr - 0.25) / 0.15)
            z_eng = max(z_eng, min(6.0, max(2.2, ratio_sev)))
            anomalies.append(
                f"Abnormally high like-to-view ratio (median={med_lr:.1%}, max={max_lr:.1%}; training p99=9.3%/19.2%)"
            )

        # Like-rate volatility wired directly from like_rate_cv (only extreme shifts beyond z > 3.0)
        if z_like_cv > 3.0:
            z_eng = max(z_eng, z_like_cv)
            anomalies.append(
                f"Volatile like-to-view ratio shift (like_rate_cv={feats['like_rate_cv']:.2f}, z={z_like_cv:.2f})"
            )

        # Constant or suspiciously repetitive comment counts (never triggered when comments are missing)
        if c_cv is not None and c_uniq is not None and c_mean is not None and c_mean >= 10.0:
            if c_cv == 0.0 or (c_cv < 0.05 and c_uniq <= 0.20):
                z_eng = max(z_eng, 2.5)
                anomalies.append(
                    f"Repetitive/constant comment counts (comment_cv={c_cv:.3f}, unique_ratio={c_uniq:.2f})"
                )

        composite_anomaly = max(z_spike, z_gap, z_topic_calc, z_eng) + 0.25 * (z_spike + z_gap + z_topic_calc + z_eng)
        trust_score = float(np.clip(100.0 * np.exp(-0.25 * composite_anomaly), 0.0, 100.0))

        trust_category = "HIGH_TRUST" if trust_score >= 65 else ("MODERATE_TRUST" if trust_score >= 35 else "LOW_TRUST")
        classification_status = feats.get("classification_status", "full_coverage_no_abstention")
        if classification_status == "insufficient_confident_predictions":
            confidence = "LOW_CLASSIFICATION_EVIDENCE"
        else:
            confidence = "HIGH" if len(df) >= 20 else "MODERATE"

        # B. CAMPAIGN SUITABILITY (independent of trust; strict word-boundary token/phrase matching)
        brief_topics = [t.strip().lower() for t in campaign_brief.get("topics", []) if str(t).strip()]
        avoid_terms = [a.strip().lower() for a in campaign_brief.get("avoid", []) if str(a).strip()]
        creator_dom = str(creator_info.get("domain", "")).strip().lower()

        titles = df["title"].fillna("").astype(str)
        descs = df["description"].fillna("").astype(str) if "description" in df.columns else pd.Series([""] * len(df))
        texts = (titles + " " + descs).str.lower()
        all_text = " ".join(texts.tolist())

        # Predicted dominant domain from causal history (P2 excludes low-confidence abstentions)
        if self.confidence_threshold is not None:
            probs = self.content_clf.predict_proba(texts.tolist())
            classes = np.array(self.content_clf.classes_)
            max_p = probs.max(axis=1)
            conf_mask = max_p >= self.confidence_threshold
            if conf_mask.any():
                pred_doms = classes[probs[conf_mask].argmax(axis=1)]
                dominant_pred_dom = str(pd.Series(pred_doms).mode().iloc[0])
            else:
                dominant_pred_dom = "ambiguous_low_confidence"
            suit_confident = int(conf_mask.sum())
            suit_abstained = int(len(df) - suit_confident)
        else:
            pred_doms = self.content_clf.predict(texts.tolist())
            dominant_pred_dom = str(pd.Series(pred_doms).mode().iloc[0])
            suit_confident = len(df)
            suit_abstained = 0

        dom_for_match = "" if dominant_pred_dom == "ambiguous_low_confidence" else dominant_pred_dom.lower()
        topic_matches = [
            t for t in brief_topics
            if _term_matches(t, creator_dom) or (dom_for_match and _term_matches(t, dom_for_match)) or _term_matches(t, all_text)
        ]
        avoid_hits = [a for a in avoid_terms if _term_matches(a, all_text)]

        suitable = (len(topic_matches) > 0) and (len(avoid_hits) == 0)
        suitability_reasons = []
        if topic_matches:
            suitability_reasons.append(f"Matches brief topics: {topic_matches}")
        else:
            suitability_reasons.append(f"No match to brief topics {brief_topics} (creator domain='{creator_dom}', classified='{dominant_pred_dom}')")
        if dominant_pred_dom == "ambiguous_low_confidence":
            suitability_reasons.append(
                f"All {suit_abstained} posts abstained below confidence threshold {self.confidence_threshold:.2f}; abstention is not counted as a domain mismatch or automatic trust signal."
            )
        elif suit_abstained > 0:
            suitability_reasons.append(
                f"{suit_abstained}/{len(df)} posts abstained below confidence threshold {self.confidence_threshold:.2f}."
            )
        if avoid_hits:
            suitability_reasons.append(f"Triggered brief avoid terms: {avoid_hits}")

        return {
            "creator_name": creator_info.get("creator_name", "Unknown"),
            "prediction_date": pred_dt.isoformat(),
            "posts_audited": len(df),
            "classifier_mode": self.classifier_mode,
            "classifier_artifact": self.content_clf_name,
            "confidence_threshold": self.confidence_threshold,
            "abstention_summary": {
                "classification_status": classification_status,
                "confident_posts": feats.get("confident_count", suit_confident),
                "abstained_posts": feats.get("abstained_count", suit_abstained),
                "coverage": round(float(feats["classification_coverage"]), 4) if feats.get("classification_coverage") is not None else round(suit_confident / len(df), 4),
                "earlier_confident_posts": feats.get("earlier_confident_count"),
                "recent_confident_posts": feats.get("recent_confident_count"),
            },
            "trust_assessment": {
                "trust_score": round(trust_score, 2),
                "trust_category": trust_category,
                "composite_anomaly_score": round(float(composite_anomaly), 4),
                "anomalies_detected": anomalies if anomalies else ["None"],
                "confidence": confidence,
                "evidence": {
                    "z_spike": round(z_spike, 3),
                    "z_gap": round(z_gap, 3),
                    "z_topic_shift": round(z_topic, 3) if z_topic is not None else None,
                    "z_engagement": round(z_eng, 3),
                    "like_rate_cv": round(feats["like_rate_cv"], 4),
                    "median_like_rate": round(med_lr, 4),
                    "max_like_rate": round(max_lr, 4),
                    "comment_count_cv": round(c_cv, 4) if c_cv is not None else None,
                    "comment_unique_ratio": round(c_uniq, 4) if c_uniq is not None else None,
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
