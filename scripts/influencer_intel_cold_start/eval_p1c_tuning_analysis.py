"""P1-C: Strictly TRAINING + TUNING generalization & cold-start analysis for Influencer Intel.

Drops ALL final_test rows immediately upon load. Does NOT modify frozen v1/v2 artifacts.
"""
import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE / "scripts" / "influencer_intel_v2"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cold_start_router import InfluencerIntelRouter

V2_DIR = BASE / "models" / "influencer_intel_v2"
DATA_V2 = BASE / "data" / "processed" / "influencer_intel_v2" / "dataset_v2.csv"

df = pd.read_csv(DATA_V2)
# STRICT ISOLATION: Drop final_test immediately!
df = df[df["date_split"] != "final_test"].copy()
train_df = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "training")].copy()
tune_df = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "tuning")].copy()

with open(V2_DIR / "model_config_v2.json", "r", encoding="utf-8") as f:
    mcfg = json.load(f)
v2_model = joblib.load(V2_DIR / "influencer_intel_v2_model.joblib")
feat_cols = list(mcfg.get("numeric_features", [])) + list(mcfg.get("categorical_features", ["domain"]))
cat_cols = list(mcfg.get("categorical_features", ["domain"]))
num_cols = list(mcfg.get("numeric_features", []))

y_tr = train_df["target"].values.astype(float)
y_tu = tune_df["target"].values.astype(float)
base_mae = float(np.mean(np.abs(y_tu)))
v2_pred = v2_model.predict(tune_df[feat_cols])
v2_mae = float(np.mean(np.abs(y_tu - v2_pred)))

print(f"=== P1-C TUNING ISOLATION (train n={len(train_df)}, tune n={len(tune_df)}, final_test DROPPED) ===")
print(f"Usual baseline MAE: {base_mae:.5f} | Frozen v2 MAE: {v2_mae:.5f} ({(base_mae - v2_mae)/base_mae*100:+.2f}%)")

# 1. Per-domain generalization on tuning
tune_eval = tune_df[["channel_id", "domain", "target"]].copy()
tune_eval["abs_base"] = np.abs(y_tu)
tune_eval["abs_v2"] = np.abs(y_tu - v2_pred)
print("\n=== PER-DOMAIN GENERALIZATION (TUNING) ===")
dom_sum = tune_eval.groupby("domain").agg(
    n=("target", "size"),
    creators=("channel_id", "nunique"),
    base_mae=("abs_base", "mean"),
    v2_mae=("abs_v2", "mean"),
)
dom_sum["imp_pct"] = (dom_sum["base_mae"] - dom_sum["v2_mae"]) / dom_sum["base_mae"] * 100.0
print(dom_sum.sort_values("n", ascending=False).round(4).to_string())

# 2. Experimental tuning candidates (NO final_test access, saved nowhere over frozen models)
print("\n=== EXPERIMENTAL CANDIDATES (TRAINING FIT -> TUNING EVAL) ===")
def make_pipe(est, use_domain=True):
    cols = (["domain"] if use_domain else []) + num_cols
    trs = [("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num_cols)]
    if use_domain:
        trs.append(("cat", OneHotEncoder(handle_unknown="ignore"), ["domain"]))
    return cols, Pipeline([("prep", ColumnTransformer(trs)), ("est", est)])

def boot_ci(cids, abs_base, abs_mod, n_boot=1000, seed=42):
    rng = np.random.default_rng(seed)
    uc = np.unique(cids)
    idx_map = {c: np.where(cids == c)[0] for c in uc}
    diffs = []
    for _ in range(n_boot):
        samp = rng.choice(uc, size=len(uc), replace=True)
        idx = np.concatenate([idx_map[c] for c in samp])
        diffs.append(float(np.mean(abs_base[idx] - abs_mod[idx])))
    return float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))

abs_b = np.abs(y_tu)
cids_tu = tune_df["channel_id"].values
cands = [
    ("frozen_v2_Ridge100_dom", Ridge(alpha=100.0), True),
    ("exp_Ridge300_dom", Ridge(alpha=300.0), True),
    ("exp_Ridge500_dom", Ridge(alpha=500.0), True),
    ("exp_Ridge100_nodom", Ridge(alpha=100.0), False),
    ("exp_Ridge300_nodom", Ridge(alpha=300.0), False),
    ("exp_Huber_a10_nodom", HuberRegressor(alpha=10.0, epsilon=1.35, max_iter=500), False),
    ("exp_Huber_a50_nodom", HuberRegressor(alpha=50.0, epsilon=1.35, max_iter=500), False),
    ("exp_Huber_a100_dom", HuberRegressor(alpha=100.0, epsilon=1.35, max_iter=500), True),
]
for label, est, use_d in cands:
    cols, pipe = make_pipe(est, use_d)
    pipe.fit(train_df[cols], y_tr)
    pred = pipe.predict(tune_df[cols])
    mae = float(np.mean(np.abs(y_tu - pred)))
    imp = (base_mae - mae) / base_mae * 100.0
    lo, hi = boot_ci(cids_tu, abs_b, np.abs(y_tu - pred))
    print(f"  {label:24s} | tune_mae={mae:.5f} | imp={imp:+.3f}% | 95% CI=[{lo:+.5f}, {hi:+.5f}] | CI>0? {lo > 0}")

# 3. Cold-start router check across k=1,3,5,7,9,10 on tuning summary
print("\n=== COLD-START ROUTER SUMMARY (EXISTING TUNING EVIDENCE) ===")
cs_sum = pd.read_csv(BASE / "reports" / "influencer_intel_v2" / "cold_start_tuning_summary.csv")
print(cs_sum[["method", "mean_mae", "mean_imp_pct", "min_cov", "max_cov", "mean_width", "k3_mae", "k3_cov"]].head(5).round(4).to_string(index=False))
