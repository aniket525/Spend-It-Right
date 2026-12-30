"""P2-C Read-Only Robustness Audit for Trend Scout Leading Candidates.

Strictly tuning-only (published_dt < 2026-10-01T00:00:00Z). Zero final_test access.
Zero production modifications.
Audits:
  - prod_ExpSmooth_3b_a0.40_raw
  - ExpSmooth_6b_a0.55_share_of_posts
  - ExpSmooth_6b_a0.25_raw_count_ratio
"""

import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "trend_scout"
PROC_DIR = BASE_DIR / "data" / "processed"
OUT_JSON = BASE_DIR / "reports" / "p2" / "p2c_robustness_results.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix
from eval_p2c_normalized_buckets import FINAL_TEST_START, TUNING_DATES, MIN_PREV_8W, forecast_topic


CANDIDATES = [
    ("prod_3b_a0.40_raw", "ExpSmoothing_prod_raw", 3, 0.40, "none"),
    ("6b_a0.55_share_of_posts", "ExpSmoothing_norm", 6, 0.55, "share_of_posts"),
    ("6b_a0.25_raw_count_ratio", "ExpSmoothing_norm", 6, 0.25, "raw_count_ratio"),
]


def evaluate_cutoffs(
    videos: pd.DataFrame,
    topics_df: pd.DataFrame,
    topic_hits: dict,
    topic_filter: str = "non_noise",
    drop_bucket_idx: int | None = None,
    hist_active_scale: float = 1.0,
):
    pub = videos["published_dt"]
    per_cutoff = {c[0]: [] for c in CANDIDATES}
    paired_errors = {c[0]: {} for c in CANDIDATES}  # topic_id -> list of abs errors across cutoffs

    for d_str in TUNING_DATES:
        pred_dt = pd.to_datetime(d_str, utc=True)
        bucket_masks = [
            ((pub >= pred_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub < pred_dt - pd.Timedelta(weeks=4 * i))).values
            for i in range(6)
        ]
        bucket_posts = [int(m.sum()) for m in bucket_masks]
        bucket_active = [int(videos.loc[m, "channel_id"].nunique()) for m in bucket_masks]

        # Sensitivity perturbations on historical buckets (i >= 1)
        if drop_bucket_idx is not None and 1 <= drop_bucket_idx < 6:
            bucket_posts[drop_bucket_idx] = 0
            bucket_active[drop_bucket_idx] = 0
        if hist_active_scale != 1.0:
            for i in range(1, 6):
                bucket_active[i] = max(1, int(round(bucket_active[i] * hist_active_scale))) if bucket_active[i] > 0 else 0

        for label, method, nb, alpha, norm in CANDIDATES:
            rows = []
            for _, trow in topics_df.iterrows():
                is_noise = trow["topic_type"] == "historical_term"
                if topic_filter == "non_noise" and is_noise:
                    continue
                if topic_filter == "noise_only" and not is_noise:
                    continue
                tid = trow["topic_id"]
                h = topic_hits[tid].values
                c_p4 = int((h & bucket_masks[0]).sum())
                c_p4_8 = int((h & bucket_masks[1]).sum())
                if (c_p4 + c_p4_8) < MIN_PREV_8W:
                    continue
                c_n4 = int((h & (pub >= pred_dt).values & (pub < pred_dt + pd.Timedelta(weeks=4)).values).sum())
                actual = (c_n4 + 5.0) / (c_p4 + 5.0)
                pred = forecast_topic(h, pub, bucket_masks, bucket_posts, bucket_active, pred_dt, method, nb, alpha, norm)
                rows.append({"topic_id": tid, "actual": actual, "pred": pred, "ae": abs(actual - pred)})
                paired_errors[label].setdefault(tid, []).append(abs(actual - pred))

            df = pd.DataFrame(rows)
            n_tot = len(df)
            k_top = min(10, n_tot)
            h10 = len(set(df.nlargest(k_top, "actual")["topic_id"]) & set(df.nlargest(k_top, "pred")["topic_id"]))
            mae = float(df["ae"].mean())
            sp = float(df["actual"].corr(df["pred"], method="spearman")) if df["pred"].nunique() > 1 else 0.0
            per_cutoff[label].append({
                "date": d_str,
                "eligible": n_tot,
                "hits_at_10": h10,
                "mae": round(mae, 4),
                "spearman": round(sp, 4),
                "rising_pct": round(100.0 * float((df["pred"] > 1.02).sum()) / n_tot, 1),
                "neutral_pct": round(100.0 * float(((df["pred"] >= 0.98) & (df["pred"] <= 1.02)).sum()) / n_tot, 1),
                "declining_pct": round(100.0 * float((df["pred"] < 0.98).sum()) / n_tot, 1),
            })

    summary = {}
    for label, _, _, _, _ in CANDIDATES:
        pcs = per_cutoff[label]
        summary[label] = {
            "avg_hits_at_10": round(float(np.mean([p["hits_at_10"] for p in pcs])), 3),
            "hits_std": round(float(np.std([p["hits_at_10"] for p in pcs])), 3),
            "avg_mae": round(float(np.mean([p["mae"] for p in pcs])), 4),
            "avg_spearman": round(float(np.mean([p["spearman"] for p in pcs])), 4),
            "avg_rising_pct": round(float(np.mean([p["rising_pct"] for p in pcs])), 1),
            "avg_neutral_pct": round(float(np.mean([p["neutral_pct"] for p in pcs])), 1),
            "avg_declining_pct": round(float(np.mean([p["declining_pct"] for p in pcs])), 1),
            "per_cutoff": pcs,
        }
    return summary, paired_errors


def paired_topic_bootstrap_ci(paired_errors: dict, base_label: str, cand_label: str, n_boot: int = 2000, seed: int = 42) -> dict:
    """Paired bootstrap CI for MAE improvement = mean_MAE(base) - mean_MAE(cand), resampling topics."""
    common_tids = sorted(set(paired_errors[base_label].keys()) & set(paired_errors[cand_label].keys()))
    base_t = np.array([float(np.mean(paired_errors[base_label][t])) for t in common_tids])
    cand_t = np.array([float(np.mean(paired_errors[cand_label][t])) for t in common_tids])
    diffs = base_t - cand_t  # positive means candidate has lower MAE than baseline
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(diffs), size=(n_boot, len(diffs)))
    boot_means = diffs[idx].mean(axis=1)
    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    return {
        "n_topics": len(common_tids),
        "mean_mae_improvement": round(float(diffs.mean()), 4),
        "ci_95_low": round(float(lo), 4),
        "ci_95_high": round(float(hi), 4),
        "excludes_zero": bool(lo > 0.0 or hi < 0.0),
    }


def normalization_numerical_example(videos: pd.DataFrame, topics_df: pd.DataFrame, topic_hits: dict) -> dict:
    ref_dt = pd.to_datetime("2026-09-03", utc=True)
    pub = videos["published_dt"]
    b_masks = [((pub >= ref_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub < ref_dt - pd.Timedelta(weeks=4 * i))).values for i in range(6)]
    b_posts = [int(m.sum()) for m in b_masks]
    b_active = [int(videos.loc[m, "channel_id"].nunique()) for m in b_masks]
    max_scale = round(b_active[0] / min(b_active), 3)

    trow = topics_df[topics_df["topic_name"] == "Domain: Finance"].iloc[0]
    h = topic_hits[trow["topic_id"]].values
    raw_counts = [int((h & m).sum()) for m in b_masks]
    scaled_counts = [round(raw_counts[i] * (b_active[0] / b_active[i]), 2) for i in range(6)]
    shares = [round(raw_counts[i] / b_posts[i], 4) for i in range(6)]

    return {
        "reference_date": "2026-09-03",
        "topic": "Domain: Finance",
        "bucket_posts_recent_to_old": b_posts,
        "bucket_active_creators_recent_to_old": b_active,
        "max_active_creator_scale_factor": max_scale,
        "raw_topic_counts_recent_to_old": raw_counts,
        "raw_count_ratio_scaled_counts": scaled_counts,
        "share_of_posts_values": shares,
        "pred_prod_3b": round(forecast_topic(h, pub, b_masks, b_posts, b_active, ref_dt, "ExpSmoothing_prod_raw", 3, 0.40, "none"), 4),
        "pred_6b_a0.55_share": round(forecast_topic(h, pub, b_masks, b_posts, b_active, ref_dt, "ExpSmoothing_norm", 6, 0.55, "share_of_posts"), 4),
        "pred_6b_a0.25_ratio": round(forecast_topic(h, pub, b_masks, b_posts, b_active, ref_dt, "ExpSmoothing_norm", 6, 0.25, "raw_count_ratio"), 4),
    }


def main():
    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    videos = videos[videos["published_dt"] < FINAL_TEST_START].copy().reset_index(drop=True)
    topics_df = load_frozen_topics(MODEL_DIR / "frozen_topics.csv")
    topic_hits = build_topic_hit_matrix(videos, topics_df)

    # 1 & 3. Chronological per-cutoff + Noise vs Non-Noise vs All 65
    res_non, err_non = evaluate_cutoffs(videos, topics_df, topic_hits, "non_noise")
    res_all, err_all = evaluate_cutoffs(videos, topics_df, topic_hits, "all")
    res_noise, err_noise = evaluate_cutoffs(videos, topics_df, topic_hits, "noise_only")

    print("=== CHRONOLOGICAL PER-CUTOFF (NON-NOISE TOPICS) ===")
    for label, s in res_non.items():
        print(f"\n[{label}] avg_H@10={s['avg_hits_at_10']:.2f} (std={s['hits_std']:.2f}) | avg_MAE={s['avg_mae']:.4f} | avg_rho={s['avg_spearman']:+.3f}")
        for pc in s["per_cutoff"]:
            print(f"  {pc['date']} | elig={pc['eligible']} | H@10={pc['hits_at_10']} | MAE={pc['mae']:.4f} | rho={pc['spearman']:+.3f} | R/N/D={pc['rising_pct']}/{pc['neutral_pct']}/{pc['declining_pct']}")

    print("\n=== NOISE-TOPIC BREAKDOWN (POOLED TUNING AVERAGES) ===")
    for scope, res in [("all_65", res_all), ("non_noise", res_non), ("noise_only", res_noise)]:
        print(f"Scope={scope}:")
        for label, s in res.items():
            print(f"  {label:<26s} H@10={s['avg_hits_at_10']:.2f} | MAE={s['avg_mae']:.4f} | rho={s['avg_spearman']:+.3f} | R/N/D={s['avg_rising_pct']}/{s['avg_neutral_pct']}/{s['avg_declining_pct']}")

    # 2. Normalization numerical example
    norm_ex = normalization_numerical_example(videos, topics_df, topic_hits)
    print("\n=== NORMALIZATION NUMERICAL EXAMPLE (2026-09-03, Domain: Finance) ===")
    print(json.dumps(norm_ex, indent=2))

    # 4. Sensitivity analysis (non-noise topics)
    sens = {}
    top_creator_id = str(videos["channel_id"].value_counts().index[0])
    top_creator_n = int(videos["channel_id"].value_counts().iloc[0])
    v_no_top = videos[videos["channel_id"].astype(str) != top_creator_id].copy().reset_index(drop=True)
    th_no_top = build_topic_hit_matrix(v_no_top, topics_df)

    for sname, vv, th, dbi, sc in [
        ("drop_bucket_w16_w12", videos, topic_hits, 3, 1.0),
        ("hist_active_minus_10pct", videos, topic_hits, None, 0.90),
        ("hist_active_minus_20pct", videos, topic_hits, None, 0.80),
        (f"remove_most_active_creator({top_creator_n}p)", v_no_top, th_no_top, None, 1.0),
    ]:
        sr, _ = evaluate_cutoffs(vv, topics_df, th, "non_noise", drop_bucket_idx=dbi, hist_active_scale=sc)
        sens[sname] = {k: {"avg_hits_at_10": v["avg_hits_at_10"], "avg_mae": v["avg_mae"], "avg_spearman": v["avg_spearman"]} for k, v in sr.items()}

    print("\n=== SENSITIVITY ANALYSIS (NON-NOISE TOPICS) ===")
    for sname, sr in sens.items():
        print(f"Scenario: {sname}")
        for k, v in sr.items():
            print(f"  {k:<26s} H@10={v['avg_hits_at_10']:.2f} | MAE={v['avg_mae']:.4f} | rho={v['avg_spearman']:+.3f}")

    # 5. Paired topic-cluster bootstrap CIs (MAE improvement over prod_3b_a0.40_raw)
    boot = {"non_noise": {}, "all_65": {}}
    print("\n=== PAIRED TOPIC BOOTSTRAP 95% CI FOR MAE IMPROVEMENT (prod - cand; >0 favors cand) ===")
    for scope, errs in [("non_noise", err_non), ("all_65", err_all)]:
        for cand in ["6b_a0.55_share_of_posts", "6b_a0.25_raw_count_ratio"]:
            ci = paired_topic_bootstrap_ci(errs, "prod_3b_a0.40_raw", cand)
            boot[scope][cand] = ci
            print(f"  [{scope:<9s}] {cand:<26s} n={ci['n_topics']} | dMAE={ci['mean_mae_improvement']:+.4f} | 95% CI=[{ci['ci_95_low']:+.4f}, {ci['ci_95_high']:+.4f}] | excl_zero={ci['excludes_zero']}")

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "split": "tuning_only",
            "final_test_accessed": False,
            "chronological_non_noise": res_non,
            "chronological_all_65": res_all,
            "chronological_noise_only": res_noise,
            "normalization_example": norm_ex,
            "sensitivity_analysis": sens,
            "paired_topic_bootstrap_ci": boot,
        }, f, indent=2)
    print(f"\nSaved: {OUT_JSON}")


if __name__ == "__main__":
    main()
