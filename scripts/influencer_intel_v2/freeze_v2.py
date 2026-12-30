"""Stage 4: Freeze the selected Influencer Intel v2 model, PI calibrator, config, and SHA-256 hashes.

After this runs, final evaluation (Stage 6) may read final_test exactly ONCE.
Never re-tune or overwrite frozen v2 artifacts after freezing.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import joblib
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_V2 = BASE_DIR / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"
PROC_VID = BASE_DIR / "data" / "processed" / "processed_videos.csv"
REPRO_CFG = BASE_DIR / "reports" / "compliance" / "reproducibility_config.json"
UNSEEN_CSV = BASE_DIR / "reports" / "compliance" / "unseen_creators.csv"
MODEL_DIR = BASE_DIR / "models" / "influencer_intel_v2"
REP_DIR = BASE_DIR / "reports" / "influencer_intel_v2"

SELECTED_PI_METHOD = "blend_std_asym_trainOOF_cal"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_git_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=BASE_DIR, capture_output=True, text=True, timeout=5
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "NOT_A_GIT_REPO"


def main():
    cand_model_path = MODEL_DIR / "candidate_v2_model.joblib"
    cand_pi_path = MODEL_DIR / "candidate_v2_pi_artifacts.joblib"
    cand_sum_path = REP_DIR / "tuning_selection_candidate.json"
    pi_cmp_path = REP_DIR / "pi_method_comparison.csv"

    assert cand_model_path.exists() and cand_pi_path.exists() and cand_sum_path.exists()
    with open(cand_sum_path, "r", encoding="utf-8") as f:
        summary = json.load(f)
    pi_cmp = pd.read_csv(pi_cmp_path)
    pi_row = pi_cmp[pi_cmp["method"] == SELECTED_PI_METHOD].iloc[0].to_dict()

    # Copy to frozen filenames
    frozen_model = MODEL_DIR / "influencer_intel_v2_model.joblib"
    frozen_pi = MODEL_DIR / "influencer_intel_v2_pi_artifacts.joblib"
    shutil.copy2(cand_model_path, frozen_model)
    shutil.copy2(cand_pi_path, frozen_pi)

    pi_art = joblib.load(frozen_pi)
    cal = pi_art["calibrations"][SELECTED_PI_METHOD]

    model_config = {
        "version": "v2",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_key": summary["best_key"],
        "feature_set": summary["feature_set"],
        "model_family": summary["model"],
        "hyperparameters": {"alpha": 100.0} if summary["model"] == "Ridge_a100" else {},
        "random_seed": 42,
        "numeric_features": summary["num_cols"],
        "categorical_features": summary["cat_cols"],
        "use_tfidf": summary["use_tfidf"],
        "n_numeric_features": len(summary["num_cols"]),
        "n_categorical_features": len(summary["cat_cols"]),
        "selected_pi_method": SELECTED_PI_METHOD,
        "pi_calibration": {
            "blend_a": pi_art["blend_a"],
            "blend_b": pi_art["blend_b"],
            "q10_scaled": cal["q10"],
            "q90_scaled": cal["q90"],
            "oof_tune_coverage_pct": float(pi_row["oof_tune_coverage_pct"]),
            "oof_tune_mean_width": float(pi_row["oof_tune_mean_width"]),
        },
        "baseline_intervals": {
            "train_q10": pi_art["baseline_train_q10"],
            "train_q90": pi_art["baseline_train_q90"],
            "train_width": float(pi_art["baseline_train_q90"] - pi_art["baseline_train_q10"]),
            "tune_q10": pi_art["baseline_tune_q10"],
            "tune_q90": pi_art["baseline_tune_q90"],
            "tune_width": float(pi_art["baseline_tune_q90"] - pi_art["baseline_tune_q10"]),
        },
        "training_and_tuning_metrics": summary,
    }
    cfg_out = MODEL_DIR / "model_config_v2.json"
    with open(cfg_out, "w", encoding="utf-8") as f:
        json.dump(model_config, f, indent=2)

    freeze_manifest = {
        "status": "FROZEN",
        "frozen_at_utc": model_config["frozen_at_utc"],
        "git_commit": get_git_commit(),
        "final_test_accessed_before_freeze": False,
        "selected_key": summary["best_key"],
        "selected_pi_method": SELECTED_PI_METHOD,
        "hashes_sha256": {
            "processed_videos_csv": sha256_file(PROC_VID),
            "reproducibility_config_json": sha256_file(REPRO_CFG),
            "unseen_creators_csv": sha256_file(UNSEEN_CSV),
            "dataset_v2_csv": sha256_file(DATA_V2),
            "frozen_model_joblib": sha256_file(frozen_model),
            "frozen_pi_artifacts_joblib": sha256_file(frozen_pi),
            "model_config_v2_json": sha256_file(cfg_out),
            "build_v2_dataset_py": sha256_file(Path(__file__).resolve().parent / "build_v2_dataset.py"),
            "train_and_tune_v2_py": sha256_file(Path(__file__).resolve().parent / "train_and_tune_v2.py"),
        },
    }
    manifest_out = MODEL_DIR / "freeze_manifest.json"
    with open(manifest_out, "w", encoding="utf-8") as f:
        json.dump(freeze_manifest, f, indent=2)
    with open(REP_DIR / "freeze_manifest.json", "w", encoding="utf-8") as f:
        json.dump(freeze_manifest, f, indent=2)

    print("=== INFLUENCER INTEL V2 FROZEN ===")
    print(json.dumps(freeze_manifest, indent=2))
    print("\nPI Calibration:", json.dumps(model_config["pi_calibration"], indent=2))


if __name__ == "__main__":
    main()
