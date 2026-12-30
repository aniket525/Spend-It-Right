"""P1-B: Strictly TUNING-split comparison of hard trust cutoff vs soft single-signal risk penalty
on both clean tuning dates and 20%-altered tuning dates (NO final_test access!).
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE / "scripts" / "planner"))
sys.path.insert(0, str(BASE / "scripts" / "campaign_auditor"))

from baselines import run_most_followed_baseline, run_planner_baseline
from campaign_auditor_agent import CampaignAuditorAgent
from eligibility import filter_eligible_creators
from evaluate_5date_realized import DEFAULT_BRIEF, SPLIT_DATES, compute_realized_28d
from optimizer import solve_budget_allocation
from rate_card import get_rate_card_price


def main():
    c_df = pd.read_csv(BASE / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE / "data" / "processed" / "processed_videos.csv")
    v_df["published_dt"] = pd.to_datetime(v_df["published_at"], utc=True, errors="coerce")
    aud = CampaignAuditorAgent()
    dates = SPLIT_DATES["tuning"]
    budget = 1_000_000.0

    def run_variant(mode: str, altered_seed: int | None = None):
        tot_views = tot_spent = tot_alt_spend = 0.0
        tot_alt_sel = 0
        rng = np.random.default_rng(altered_seed) if altered_seed is not None else None
        for d_str in dates:
            pred_dt = pd.to_datetime(d_str, utc=True)
            elig, _ = filter_eligible_creators(c_df, v_df, DEFAULT_BRIEF, pred_dt, 3, 10)
            vh = v_df[v_df["published_dt"] < pred_dt]
            alt_cids: set[str] = set()
            if rng is not None and len(elig) > 0:
                n_alt = max(1, int(round(0.20 * len(elig))))
                alt_cids = set(rng.choice(elig["channel_id"].astype(str).str.strip().values, size=n_alt, replace=False))
            cands = []
            base_cands = []
            for _, crow in elig.iterrows():
                cid = str(crow["channel_id"]).strip()
                subs = int(crow["subscribers"])
                band, price = get_rate_card_price(subs)
                ch = vh[vh["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt").copy()
                if cid in alt_cids and len(ch) >= 10:
                    kind = hash(cid) % 3
                    if kind == 0:
                        ch.loc[ch.index[-3:], "views"] = ch.loc[ch.index[-3:], "views"] * 5.0
                    elif kind == 1:
                        k = max(1, len(ch) // 3)
                        ch = pd.concat([ch.iloc[:2], ch.iloc[2 + k:]])
                    else:
                        other = vh[vh["domain"] != crow["domain"]].head(5)
                        ch.loc[ch.index[-5:], ["title", "description"]] = other[["title", "description"]].values
                lag = ch[ch["published_dt"] <= pred_dt - pd.Timedelta(days=7)].tail(10)
                usual = float(np.median(pd.to_numeric(lag["views"], errors="coerce").values)) if len(lag) else 0.0
                base_cands.append({
                    "channel_id": cid, "creator_name": crow["creator_name"], "domain": str(crow["domain"]),
                    "subscribers": subs, "rate_card_band": band, "price_per_post": price,
                    "usual_views": usual, "expected_views": usual, "low_80_views": usual * 0.5, "high_80_views": usual * 1.5,
                })
                if mode in {"most_followed", "planner_baseline"}:
                    continue
                ar = aud.audit(crow.to_dict(), ch.to_dict(orient="records"), DEFAULT_BRIEF, d_str)
                ts = float(ar["trust_assessment"]["trust_score"])
                anoms = ar["trust_assessment"]["anomalies_detected"]
                n_anoms = 0 if anoms == ["None"] else len(anoms)
                if not ar["campaign_suitability"]["is_suitable"]:
                    continue
                if mode == "hard_35" and ts < 35.0:
                    continue
                if mode == "soft_single_signal" and ts < 35.0 and n_anoms >= 2:
                    continue
                tf = ts / 100.0
                cands.append({
                    "channel_id": cid, "creator_name": crow["creator_name"], "domain": str(crow["domain"]),
                    "subscribers": subs, "rate_card_band": band, "price_per_post": price,
                    "usual_views": usual, "expected_views": usual, "low_80_views": usual * 0.5, "high_80_views": usual * 1.5,
                    "utility_per_post": max(0.0, usual * (1.0 - 0.25 * 0.5) * tf),
                    "trust_score": ts,
                })
            if mode == "most_followed":
                allocs = run_most_followed_baseline(base_cands, budget)["allocations"]
            elif mode == "planner_baseline":
                allocs = run_planner_baseline(base_cands, budget)["allocations"]
            else:
                allocs = solve_budget_allocation(cands, budget)["allocations"]
            r = compute_realized_28d(allocs, v_df, d_str, budget, altered_cids=alt_cids)
            tot_views += r["realized_28d_views"]
            tot_spent += r["spent_inr"]
            tot_alt_sel += r["altered_selected"]
            tot_alt_spend += r["altered_spend_inr"]
        return tot_views, tot_spent, tot_alt_sel, tot_alt_spend

    print("=== TUNING CLEAN (NO ALTERATIONS, 5 DATES) ===")
    for m in ["most_followed", "planner_baseline", "hard_35", "soft_single_signal"]:
        v, s, a, asp = run_variant(m, None)
        print(f"  {m:20s} | realized={v:>12,.0f} | spent={s:>10,.0f} | util={s/5e6:.1%}")

    print("\n=== TUNING WITH 20% ALTERED CREATORS (seed=42, 5 DATES) ===")
    for m in ["planner_baseline", "hard_35", "soft_single_signal"]:
        v, s, a, asp = run_variant(m, 42)
        print(f"  {m:20s} | realized={v:>12,.0f} | spent={s:>10,.0f} | alt_sel={a} | alt_spend={asp:>10,.0f}")


if __name__ == "__main__":
    main()
