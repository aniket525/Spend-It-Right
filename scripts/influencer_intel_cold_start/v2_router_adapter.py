"""Thin adapter exposing InfluencerIntelRouter via the Planner's agent interface.

Zero model logic is duplicated here:
  - Feature extraction delegates strictly to build_v2_dataset.compute_{text,hist}_features.
  - Routing, prediction, and intervals delegate strictly to InfluencerIntelRouter.predict_one.
  - Strict eligibility filtering drops future posts, <7d immature posts, duplicates,
    invalid timestamps, and missing/invalid/negative performance records BEFORE counting k.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_v2"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_v2_dataset import compute_hist_features, compute_text_features, validate_no_future_rows
from cold_start_router import InfluencerIntelRouter


def resolve_target_duration(
    campaign_duration_seconds: float | None,
    eligible_df: pd.DataFrame,
) -> tuple[float, str]:
    """Resolve video duration using strict causal priority:
    1. Campaign-requested duration when finite and > 0.
    2. Creator's causal historical median duration from eligible posts.
    3. Unavailable (np.nan) — never silently assume 300.0 seconds.
    """
    if campaign_duration_seconds is not None and not isinstance(campaign_duration_seconds, bool):
        try:
            d = float(campaign_duration_seconds)
            if np.isfinite(d) and d > 0:
                return d, "campaign_requested"
        except (TypeError, ValueError):
            pass

    if len(eligible_df) > 0 and "duration_sec_num" in eligible_df.columns:
        valid_durs = eligible_df["duration_sec_num"].dropna()
        valid_durs = valid_durs[np.isfinite(valid_durs) & (valid_durs > 0)]
        if len(valid_durs) > 0:
            return float(np.median(valid_durs.values)), "creator_historical_median"

    return float("nan"), "unavailable"


def _parse_optional_nonneg(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return float("nan")
    try:
        num = float(val)
    except (TypeError, ValueError):
        return float("nan")
    if not np.isfinite(num) or num < 0:
        return float("nan")
    return num


class InfluencerIntelV2RouterAgent:
    """Drop-in adapter compatible with PlannerAgent's InfluencerIntelAgent contract."""

    def __init__(self, router: InfluencerIntelRouter | None = None):
        self.router = router if router is not None else InfluencerIntelRouter()

    @staticmethod
    def _filter_eligible_history(
        creator_history: list[dict] | None,
        pred_dt: pd.Timestamp,
        lag_days: int = 7,
    ) -> tuple[pd.DataFrame, int]:
        if not creator_history:
            return pd.DataFrame(), 0
        if not isinstance(creator_history, list):
            raise ValueError("creator_history must be a list of dicts.")

        cutoff = pred_dt - pd.Timedelta(days=lag_days)
        rows = []
        excluded = 0
        seen_ids: set[str] = set()

        for item in creator_history:
            if not isinstance(item, dict):
                excluded += 1
                continue
            p_dt = pd.to_datetime(item.get("published_at"), utc=True, errors="coerce")
            if pd.isna(p_dt) or p_dt > cutoff:
                excluded += 1
                continue

            vid_raw = item.get("video_id")
            if vid_raw is not None and str(vid_raw).strip() != "":
                vid = str(vid_raw).strip()
                if vid in seen_ids:
                    excluded += 1
                    continue
            else:
                vid = None

            v_num = _parse_optional_nonneg(item.get("views"))
            if np.isnan(v_num):
                excluded += 1
                continue

            if vid is not None:
                seen_ids.add(vid)

            l_num = _parse_optional_nonneg(item.get("likes"))
            c_num = _parse_optional_nonneg(item.get("comments"))
            d_raw = _parse_optional_nonneg(item.get("duration_seconds"))
            dur_num = d_raw if (not np.isnan(d_raw) and d_raw > 0) else float("nan")
            title_s = "" if item.get("title") is None or (isinstance(item.get("title"), float) and np.isnan(item.get("title"))) else str(item.get("title"))
            desc_s = "" if item.get("description") is None or (isinstance(item.get("description"), float) and np.isnan(item.get("description"))) else str(item.get("description"))

            rows.append({
                "published_dt": p_dt,
                "video_id": vid,
                "views_num": v_num,
                "likes_num": l_num,
                "comments_num": c_num,
                "duration_sec_num": dur_num,
                "title_len_num": float(len(title_s)),
                "desc_len_num": float(len(desc_s)),
                "desc_miss_num": 1.0 if len(desc_s.strip()) == 0 else 0.0,
            })

        if not rows:
            return pd.DataFrame(), excluded
        elig_df = pd.DataFrame(rows).sort_values("published_dt").reset_index(drop=True)
        validate_no_future_rows(elig_df, pred_dt, lag_days=lag_days)
        return elig_df, excluded

    def predict(
        self,
        creator_history: list[dict] | None,
        prediction_date: str,
        domain: str,
        title: str = "",
        description: str | None = None,
        duration_seconds: float | None = None,
    ) -> dict[str, Any]:
        if not prediction_date or not isinstance(prediction_date, str):
            raise ValueError("Missing or invalid prediction_date.")
        pred_dt = pd.to_datetime(prediction_date, utc=True, errors="coerce")
        if pd.isna(pred_dt):
            raise ValueError(f"Invalid prediction_date: {prediction_date!r}")
        if not domain or not isinstance(domain, str):
            raise ValueError("Missing or invalid domain.")

        elig_df, excluded_cnt = self._filter_eligible_history(creator_history, pred_dt, lag_days=7)
        k = len(elig_df)
        cur_dur, dur_source = resolve_target_duration(duration_seconds, elig_df)

        if k == 0:
            res = self.router.predict_one({"domain": domain}, n_eligible_earlier=0)
            return {
                "model_used": res["model_used"],
                "eligible_previous_post_count": 0,
                "reliability_tier": res["reliability_tier"],
                "history_disclosure": res["history_disclosure"],
                "predicted_result": res["predicted_result"],
                "predicted_target": res["predicted_target"],
                "low_80": res["low_80"],
                "high_80": res["high_80"],
                "usual_views": None,
                "expected_views": None,
                "low_80_views": None,
                "high_80_views": None,
                "duration_seconds_used": None if np.isnan(cur_dur) else round(cur_dur, 2),
                "duration_source": dur_source,
                "excluded_ineligible_posts_count": excluded_cnt,
            }

        win = elig_df.iloc[-min(k, 10):]
        usual_views = float(np.median(win["views_num"].values.astype(float)))
        cur_s60 = (1.0 if cur_dur <= 60.0 else 0.0) if np.isfinite(cur_dur) else np.nan
        cur_s180 = (1.0 if cur_dur <= 180.0 else 0.0) if np.isfinite(cur_dur) else np.nan

        tf = compute_text_features(title, "" if description is None else description)
        hf = compute_hist_features(
            win, pred_dt, cur_dur,
            tf["title_length"], tf["description_missing"], tf["description_length"],
            cur_s60, cur_s180, k, prefix="",
        )
        lv = np.log1p(np.maximum(win["views_num"].values.astype(float), 0.0))
        std_ddof1 = float(np.std(lv, ddof=1)) if len(win) >= 2 else float("nan")

        features = {
            "domain": domain,
            "publication_hour": float(pred_dt.hour),
            "duration_seconds": cur_dur,
            "log1p_duration_seconds": float(np.log1p(max(cur_dur, 0.0))) if np.isfinite(cur_dur) else np.nan,
            "is_short_le_60s": cur_s60,
            "is_short_le_180s": cur_s180,
            "is_long_ge_600s": (1.0 if cur_dur >= 600.0 else 0.0) if np.isfinite(cur_dur) else np.nan,
            "hist_log_std_ddof1": std_ddof1,
            **tf,
            **hf,
        }
        res = self.router.predict_one(features, n_eligible_earlier=k)

        exp_views = max(0.0, float(np.exp(res["predicted_result"]) * (usual_views + 1.0) - 1.0))
        lo_views = max(0.0, float(np.exp(res["low_80"]) * (usual_views + 1.0) - 1.0))
        hi_views = max(0.0, float(np.exp(res["high_80"]) * (usual_views + 1.0) - 1.0))

        return {
            "model_used": res["model_used"],
            "eligible_previous_post_count": res["eligible_previous_post_count"],
            "reliability_tier": res["reliability_tier"],
            "history_disclosure": res["history_disclosure"],
            "predicted_result": res["predicted_result"],
            "predicted_target": res["predicted_target"],
            "low_80": res["low_80"],
            "high_80": res["high_80"],
            "usual_views": round(usual_views, 2),
            "expected_views": round(exp_views, 2),
            "low_80_views": round(lo_views, 2),
            "high_80_views": round(hi_views, 2),
            "duration_seconds_used": None if np.isnan(cur_dur) else round(cur_dur, 2),
            "duration_source": dur_source,
            "excluded_ineligible_posts_count": excluded_cnt,
        }
