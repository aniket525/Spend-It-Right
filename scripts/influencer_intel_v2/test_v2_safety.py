"""Unit & leakage-guard tests for Influencer Intel v2."""
from __future__ import annotations

import pandas as pd
import numpy as np
import pytest

from build_v2_dataset import (
    FORBIDDEN_MODEL_FEATURES,
    compute_hist_features,
    validate_no_future_rows,
)


def assert_clean_splits(train_df: pd.DataFrame, tune_df: pd.DataFrame, unseen_ids: set[str]) -> None:
    """Strict non-vacuous split assertions (fixes v1 train_influencer_intel.py:31 bug)."""
    if len(train_df) == 0 or len(tune_df) == 0:
        raise AssertionError("Training or tuning split is empty.")
    if not (train_df["date_split"] == "training").all():
        bad = sorted(train_df["date_split"].unique().tolist())
        raise AssertionError(f"Non-training date_split rows in train_df: {bad}")
    if not (tune_df["date_split"] == "tuning").all():
        bad = sorted(tune_df["date_split"].unique().tolist())
        raise AssertionError(f"Non-tuning date_split rows in tune_df: {bad}")
    if not (train_df["creator_split"] == "training_creator").all():
        raise AssertionError("Unseen creator leaked into train_df!")
    if not (tune_df["creator_split"] == "training_creator").all():
        raise AssertionError("Unseen creator leaked into tune_df!")
    if set(train_df["channel_id"].astype(str).str.strip()) & unseen_ids:
        raise AssertionError("Unseen channel_id found in train_df!")
    if set(tune_df["channel_id"].astype(str).str.strip()) & unseen_ids:
        raise AssertionError("Unseen channel_id found in tune_df!")


def assert_no_forbidden_features(feature_cols: list[str]) -> None:
    bad = sorted(set(feature_cols) & FORBIDDEN_MODEL_FEATURES)
    if bad:
        raise AssertionError(f"Forbidden leakage features detected: {bad}")
    for col in feature_cols:
        if col.startswith("h3_"):
            raise AssertionError(f"Evaluation-only h3 feature must not be used in training: {col}")


def _make_hist_df(dates: list[str], views: list[float]) -> pd.DataFrame:
    n = len(dates)
    return pd.DataFrame({
        "published_dt": pd.to_datetime(dates, utc=True),
        "views_num": views,
        "likes_num": [v * 0.05 for v in views],
        "comments_num": [v * 0.005 for v in views],
        "duration_sec_num": [120.0] * n,
        "title_len_num": [40.0] * n,
        "desc_len_num": [100.0] * n,
        "desc_miss_num": [0.0] * n,
    })


def test_split_guard_rejects_final_test_in_train():
    tr = pd.DataFrame({"date_split": ["training", "final_test"], "creator_split": ["training_creator", "training_creator"], "channel_id": ["C1", "C2"]})
    tu = pd.DataFrame({"date_split": ["tuning"], "creator_split": ["training_creator"], "channel_id": ["C3"]})
    with pytest.raises(AssertionError, match="Non-training"):
        assert_clean_splits(tr, tu, {"U1"})


def test_split_guard_rejects_final_test_in_tune():
    tr = pd.DataFrame({"date_split": ["training"], "creator_split": ["training_creator"], "channel_id": ["C1"]})
    tu = pd.DataFrame({"date_split": ["tuning", "final_test"], "creator_split": ["training_creator", "training_creator"], "channel_id": ["C3", "C4"]})
    with pytest.raises(AssertionError, match="Non-tuning"):
        assert_clean_splits(tr, tu, {"U1"})


def test_split_guard_rejects_unseen_creator_overlap():
    tr = pd.DataFrame({"date_split": ["training"], "creator_split": ["training_creator"], "channel_id": ["U1"]})
    tu = pd.DataFrame({"date_split": ["tuning"], "creator_split": ["training_creator"], "channel_id": ["C3"]})
    with pytest.raises(AssertionError, match="Unseen channel_id"):
        assert_clean_splits(tr, tu, {"U1"})


def test_forbidden_feature_guard_rejects_subscribers_and_views():
    for bad in ["subscribers", "subscriber_count", "views", "actual_views", "likes", "comments", "target", "usual_views", "video_age_days"]:
        with pytest.raises(AssertionError, match="Forbidden leakage"):
            assert_no_forbidden_features(["title_length", bad])


def test_temporal_lag_guard_rejects_recent_post():
    pred_dt = pd.Timestamp("2026-10-15T00:00:00Z")
    hist = _make_hist_df(["2026-10-01T00:00:00Z", "2026-10-10T00:00:00Z"], [1000.0, 2000.0])
    with pytest.raises(ValueError, match="Temporal leakage"):
        validate_no_future_rows(hist, pred_dt, lag_days=7)


def test_h3_trend_is_nan_instead_of_degenerate_zero():
    pred_dt = pd.Timestamp("2026-10-15T00:00:00Z")
    hist3 = _make_hist_df(
        ["2026-09-01T00:00:00Z", "2026-09-10T00:00:00Z", "2026-09-20T00:00:00Z"],
        [1000.0, 2000.0, 5000.0],
    )
    feats3 = compute_hist_features(hist3, pred_dt, 120.0, 40.0, 0.0, 100.0, 0.0, 1.0, 3)
    assert np.isnan(feats3["hist_trend_3_vs_10"]), "h3 trend must be NaN, not degenerate 0.0!"
    assert np.isnan(feats3["hist_recent3_mean_ratio"]), "h3 recent3_mean_ratio must be NaN!"

    hist10 = _make_hist_df(
        [f"2026-08-{d:02d}T00:00:00Z" for d in range(1, 11)],
        [1000.0] * 7 + [5000.0, 5000.0, 5000.0],
    )
    feats10 = compute_hist_features(hist10, pred_dt, 120.0, 40.0, 0.0, 100.0, 0.0, 1.0, 10)
    assert np.isfinite(feats10["hist_trend_3_vs_10"]) and feats10["hist_trend_3_vs_10"] > 1.0
