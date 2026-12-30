import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

BASE_DIR = Path(r"c:\Users\Nitro V\.gemini\antigravity\scratch\spend-it-right")
sys.path.insert(0, str(BASE_DIR / "scripts"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "campaign_auditor"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))

from planner_agent import PlannerAgent
from topic_mapper import load_frozen_topics, build_topic_hit_matrix
from eligibility import filter_eligible_creators
from rate_card import get_rate_card_price
from optimizer import solve_budget_allocation
from baselines import run_most_followed_baseline, run_planner_baseline


def summarize_plan(name: str, allocs: list[dict], budget: float, is_baseline: bool = False) -> dict:
    spent = sum(float(a["total_cost"]) for a in allocs)
    exp_res = sum(float(a["posts_bought"]) * float(a.get("expected_views", a.get("usual_views", 0))) for a in allocs)
    low_res = sum(float(a["posts_bought"]) * float(a.get("low_80_views", 0.5 * a.get("usual_views", 0))) for a in allocs)
    high_res = sum(float(a["posts_bought"]) * float(a.get("high_80_views", 1.5 * a.get("usual_views", 0))) for a in allocs)
    obj_val = sum(float(a["posts_bought"]) * float(a.get("utility_per_post", a.get("usual_views", 0))) for a in allocs)
    return {
        "config": name,
        "num_creators": len(allocs),
        "total_posts": sum(int(a["posts_bought"]) for a in allocs),
        "total_spent": spent,
        "remaining_budget": budget - spent,
        "expected_views": exp_res,
        "low_80_views": low_res,
        "high_80_views": high_res,
        "objective_value": obj_val,
        "creators": [
            {
                "channel_id": a["channel_id"],
                "creator_name": a["creator_name"],
                "domain": a["domain"],
                "subscribers": int(a["subscribers"]),
                "posts": int(a["posts_bought"]),
                "price": int(a["price_per_post"]),
                "cost": int(a["total_cost"]),
                "exp_views": float(a.get("expected_views", a.get("usual_views", 0))),
                "low_80": float(a.get("low_80_views", 0.5 * a.get("usual_views", 0))),
                "high_80": float(a.get("high_80_views", 1.5 * a.get("usual_views", 0))),
                "trust": float(a.get("trust_score", 100.0)),
                "trend_boost": float(a.get("trend_boost", 1.0)),
                "risk_adj_views": float(a.get("risk_adjusted_views", a.get("usual_views", 0))),
                "utility": float(a.get("utility_per_post", a.get("usual_views", 0))),
            }
            for a in allocs
        ],
    }


def build_full_baseline_candidates(elig_df: pd.DataFrame, videos_df: pd.DataFrame, pred_dt: pd.Timestamp) -> list[dict]:
    v = videos_df.copy()
    v["published_dt"] = pd.to_datetime(v["published_at"], utc=True, errors="coerce")
    v_hist = v[v["published_dt"] < pred_dt]
    cands = []
    for _, crow in elig_df.iterrows():
        cid = str(crow["channel_id"]).strip()
        subs = int(crow["subscribers"])
        band, price = get_rate_card_price(subs)
        c_hist = v_hist[v_hist["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt")
        lag_posts = c_hist[c_hist["published_dt"] <= pred_dt - pd.Timedelta(days=7)].tail(10)
        usual_views = float(np.median(pd.to_numeric(lag_posts["views"], errors="coerce").values))
        cands.append({
            "channel_id": cid,
            "creator_name": crow["creator_name"],
            "domain": str(crow["domain"]),
            "subscribers": subs,
            "rate_card_band": band,
            "price_per_post": price,
            "usual_views": round(usual_views, 2),
            "expected_views": round(usual_views, 2),
            "low_80_views": round(usual_views * 0.5, 2),
            "high_80_views": round(usual_views * 1.5, 2),
            "utility_per_post": round(usual_views, 2),
        })
    return cands


def get_candidate_table(agent: PlannerAgent, brief: dict, creators: pd.DataFrame, videos: pd.DataFrame, pred_date: str,
                        use_intel=True, use_trend=True, use_audit=True) -> tuple[list[dict], list[dict], dict]:
    """Reproduce PlannerAgent candidate scoring without truncation so we can inspect every candidate."""
    pred_dt = pd.to_datetime(pred_date, utc=True)
    elig_df, pre_rejected = filter_eligible_creators(creators, videos, brief, pred_dt, 3, 10)
    topic_growth_map = {}
    trend_out = None
    topics_df = load_frozen_topics(BASE_DIR / "models" / "trend_scout" / "frozen_topics.csv")
    non_boilerplate = topics_df[topics_df["topic_type"].isin(["domain", "keyword_group"])].copy()
    if use_trend:
        trend_out = agent.trend_agent.predict(pred_dt.isoformat())
        for t in trend_out["all_eligible_topics"]:
            topic_growth_map[t["topic_id"]] = float(t["predicted_growth"])

    v = videos.copy()
    v["published_dt"] = pd.to_datetime(v["published_at"], utc=True, errors="coerce")
    v_hist = v[v["published_dt"] < pred_dt]
    params = agent.config["objective_parameters"]
    lam = float(params["risk_aversion_lambda"])
    alpha = float(params["trend_boost_alpha"])
    low_trust_thresh = float(params["low_trust_threshold"])
    brief_topics = [str(t).strip().lower() for t in brief.get("topics", [])]
    sample_title = " ".join(brief_topics) if brief_topics else "campaign post"

    cands = []
    rejected = list(pre_rejected)
    for _, crow in elig_df.iterrows():
        cid = str(crow["channel_id"]).strip()
        cname = crow["creator_name"]
        dom = str(crow["domain"])
        subs = int(crow["subscribers"])
        band, price = get_rate_card_price(subs)
        c_hist = v_hist[v_hist["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt")
        hist_records = c_hist.to_dict(orient="records")
        lag_posts = c_hist[c_hist["published_dt"] <= pred_dt - pd.Timedelta(days=7)].tail(10)
        usual_views = float(np.median(pd.to_numeric(lag_posts["views"], errors="coerce").values))

        if use_intel:
            intel_res = agent.intel_agent.predict(
                creator_history=hist_records, prediction_date=pred_dt.isoformat(),
                domain=dom, title=sample_title, description=brief.get("goal", ""), duration_seconds=300.0,
            )
            exp_views = float(intel_res["expected_views"])
            low_views = float(intel_res["low_80_views"])
            high_views = float(intel_res["high_80_views"])
            rel_perf = float(intel_res["predicted_target"])
        else:
            exp_views = usual_views
            low_views = usual_views * 0.5
            high_views = usual_views * 1.5
            rel_perf = 0.0

        if use_audit:
            audit_res = agent.auditor_agent.audit(crow.to_dict(), hist_records, brief, pred_dt.isoformat())
            trust_score = float(audit_res["trust_assessment"]["trust_score"])
            trust_cat = audit_res["trust_assessment"]["trust_category"]
            suitable = bool(audit_res["campaign_suitability"]["is_suitable"])
            if not suitable:
                rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor_unsuitable", "reasons": audit_res["campaign_suitability"]["reasons"], "trust_score": trust_score})
                continue
            if trust_score < low_trust_thresh:
                rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor_low_trust", "reasons": audit_res["trust_assessment"]["anomalies_detected"], "trust_score": trust_score})
                continue
            trust_factor = trust_score / 100.0
        else:
            trust_score = 100.0
            trust_cat = "NOT_AUDITED"
            trust_factor = 1.0

        matched_growth = 1.0
        matched_topics = []
        if use_trend and topic_growth_map:
            c_hits = build_topic_hit_matrix(c_hist, non_boilerplate)
            total_hits = 0
            w_sum = 0.0
            for _, trow in non_boilerplate.iterrows():
                tid = trow["topic_id"]
                if tid in topic_growth_map:
                    h = int(c_hits[tid].sum())
                    if h > 0:
                        w_sum += h * topic_growth_map[tid]
                        total_hits += h
                        matched_topics.append(trow["topic_name"])
            if total_hits > 0:
                matched_growth = w_sum / total_hits
        b_lo, b_hi = params["trend_boost_bounds"]
        trend_boost = float(np.clip(1.0 + alpha * (matched_growth - 1.0), b_lo, b_hi))
        downside = max(0.0, exp_views - low_views)
        risk_adj_views = max(0.0, exp_views - lam * downside)
        utility_per_post = float(np.log1p(risk_adj_views) * trend_boost * trust_factor)
        cands.append({
            "channel_id": cid, "creator_name": cname, "domain": dom, "subscribers": subs,
            "rate_card_band": band, "price_per_post": price, "usual_views": round(usual_views, 2),
            "expected_views": round(exp_views, 2), "low_80_views": round(low_views, 2),
            "high_80_views": round(high_views, 2), "predicted_relative_perf": round(rel_perf, 4),
            "trust_score": round(trust_score, 2), "trust_category": trust_cat,
            "trend_boost": round(trend_boost, 4), "matched_growth": round(matched_growth, 4),
            "matched_topics_count": len(matched_topics),
            "risk_adjusted_views": round(risk_adj_views, 2), "utility_per_post": round(utility_per_post, 2),
        })
    return cands, rejected, (trend_out or {})


def main():
    creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    videos = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    agent = PlannerAgent()
    budget = 1_000_000.0
    pred_date = "2026-10-01T00:00:00Z"
    pred_dt = pd.to_datetime(pred_date, utc=True)

    brief1 = {"brand": "Budget Gaming Headset", "goal": "Launch awareness", "topics": ["gaming", "technology", "review"], "avoid": ["gambling"]}
    brief2 = {"brand": "SIP Mutual Fund App", "goal": "Personal finance awareness", "topics": ["finance", "investing", "money"], "avoid": ["crypto", "gambling"]}

    results = {}

    # TASK 2: 6 configurations on Brief 1
    p_full = agent.build_plan(brief1, creators, videos, pred_date, total_budget=budget)
    p_no_intel = agent.build_plan(brief1, creators, videos, pred_date, total_budget=budget, use_influencer_intel=False)
    p_no_trend = agent.build_plan(brief1, creators, videos, pred_date, total_budget=budget, use_trend_scout=False)
    p_no_audit = agent.build_plan(brief1, creators, videos, pred_date, total_budget=budget, use_campaign_auditor=False)

    elig_df, _ = filter_eligible_creators(creators, videos, brief1, pred_dt, 3, 10)
    full_base_cands = build_full_baseline_candidates(elig_df, videos, pred_dt)
    p_plan_base = run_planner_baseline(full_base_cands, budget)
    p_mf_base = run_most_followed_baseline(full_base_cands, budget)

    results["task2_brief1"] = {
        "eligible_pool_size": len(elig_df),
        "A_full": summarize_plan("A. Full Planner", p_full["selected_creators"], budget),
        "B_no_intel": summarize_plan("B. No Influencer Intel", p_no_intel["selected_creators"], budget),
        "C_no_trend": summarize_plan("C. No Trend Scout", p_no_trend["selected_creators"], budget),
        "D_no_audit": summarize_plan("D. No Campaign Auditor", p_no_audit["selected_creators"], budget),
        "E_planner_baseline_full_pool": summarize_plan("E. Planner Baseline (full pool)", p_plan_base["allocations"], budget, True),
        "F_most_followed_full_pool": summarize_plan("F. Most-Followed Baseline (full pool)", p_mf_base["allocations"], budget, True),
    }

    # Brief 2 check
    b2_full = agent.build_plan(brief2, creators, videos, pred_date, total_budget=budget)
    b2_no_intel = agent.build_plan(brief2, creators, videos, pred_date, total_budget=budget, use_influencer_intel=False)
    b2_no_trend = agent.build_plan(brief2, creators, videos, pred_date, total_budget=budget, use_trend_scout=False)
    b2_no_audit = agent.build_plan(brief2, creators, videos, pred_date, total_budget=budget, use_campaign_auditor=False)
    results["task2_brief2"] = {
        "A_full": summarize_plan("A. Full Planner (Brief 2)", b2_full["selected_creators"], budget),
        "B_no_intel": summarize_plan("B. No Intel (Brief 2)", b2_no_intel["selected_creators"], budget),
        "C_no_trend": summarize_plan("C. No Trend (Brief 2)", b2_no_trend["selected_creators"], budget),
        "D_no_audit": summarize_plan("D. No Audit (Brief 2)", b2_no_audit["selected_creators"], budget),
    }

    # TASK 3: Candidate-level inspection for Brief 1
    c_full, rej_full, _ = get_candidate_table(agent, brief1, creators, videos, pred_date, True, True, True)
    c_no_intel, _, _ = get_candidate_table(agent, brief1, creators, videos, pred_date, False, True, True)
    c_no_audit, _, _ = get_candidate_table(agent, brief1, creators, videos, pred_date, True, True, False)

    df_full = pd.DataFrame(c_full).sort_values("utility_per_post", ascending=False)
    df_ni = pd.DataFrame(c_no_intel).sort_values("utility_per_post", ascending=False)
    merged_intel = df_full.merge(df_ni, on="channel_id", suffixes=("_full", "_nointel"))
    rho_intel, _ = spearmanr(merged_intel["utility_per_post_full"], merged_intel["utility_per_post_nointel"])

    results["task3_diagnostics"] = {
        "candidates_after_auditor": len(c_full),
        "candidates_without_auditor": len(c_no_audit),
        "auditor_rejected": [r for r in rej_full if str(r.get("stage", "")).startswith("auditor")],
        "intel_vs_nointel_spearman_utility": round(float(rho_intel), 6),
        "intel_top10_full": df_full.head(10)["creator_name"].tolist(),
        "intel_top10_nointel": df_ni.head(10)["creator_name"].tolist(),
        "trend_boost_unique_values": sorted(df_full["trend_boost"].unique().tolist()),
        "trend_matched_growth_unique": sorted(df_full["matched_growth"].unique().tolist()),
        "utility_scale_min": float(df_full["utility_per_post"].min()),
        "utility_scale_median": float(df_full["utility_per_post"].median()),
        "utility_scale_max": float(df_full["utility_per_post"].max()),
        "utility_1m_plus": df_full[df_full["subscribers"] >= 1_000_000][["creator_name", "price_per_post", "usual_views", "expected_views", "utility_per_post"]].to_dict(orient="records"),
        "utility_tier_250k": df_full[(df_full["subscribers"] >= 250_000) & (df_full["subscribers"] < 1_000_000)][["creator_name", "price_per_post", "usual_views", "expected_views", "utility_per_post"]].to_dict(orient="records"),
    }

    # TASK 3C: 20% Synthetic Alteration Test on eligible pool (in-memory only)
    rng = np.random.default_rng(42)
    elig_cids = elig_df["channel_id"].astype(str).str.strip().tolist()
    n_alt = max(1, int(round(0.20 * len(elig_cids))))
    alt_cids = rng.choice(elig_cids, size=n_alt, replace=False).tolist()
    alt_types = {}
    v_alt = videos.copy()
    v_alt["published_dt"] = pd.to_datetime(v_alt["published_at"], utc=True, errors="coerce")
    c_alt_df = creators.copy()
    dom_by_cid = dict(zip(creators["channel_id"].astype(str).str.strip(), creators["domain"]))

    for idx, cid in enumerate(alt_cids):
        mask_c = (v_alt["channel_id"].astype(str).str.strip() == cid) & (v_alt["published_dt"] < pred_dt)
        c_vids = v_alt[mask_c].sort_values("published_dt")
        if idx % 3 == 0:
            dates = c_vids["published_dt"].tolist()
            valid_starts = [i for i in range(len(dates)) if sum(1 for j in range(i, len(dates)) if (dates[j] - dates[i]).days <= 14) >= 2]
            if valid_starts:
                s_idx = int(rng.choice(valid_starts))
                w_end = dates[s_idx] + pd.Timedelta(days=14)
                m = mask_c & (v_alt["published_dt"] >= dates[s_idx]) & (v_alt["published_dt"] <= w_end)
                for col in ("views", "likes", "comments"):
                    v_alt.loc[m, col] = v_alt.loc[m, col] * 5
            alt_types[cid] = "multiplier_5x"
        elif idx % 3 == 1:
            n = len(c_vids)
            del_len = max(1, n // 3)
            del_start = int(rng.integers(1, max(2, n - del_len)))
            drop_idx = c_vids.index[del_start:del_start + del_len]
            v_alt = v_alt.drop(index=drop_idx)
            alt_types[cid] = "continuous_delete"
        else:
            my_dom = dom_by_cid.get(cid, "")
            unrelated = [o for o, d in dom_by_cid.items() if d != my_dom and o != cid]
            donor_cid = str(rng.choice(unrelated))
            donor_posts = v_alt[(v_alt["channel_id"].astype(str).str.strip() == donor_cid) & (v_alt["published_dt"] < pred_dt)].sort_values("published_dt").tail(5)
            if len(donor_posts) == 5 and len(c_vids) >= 5:
                target_idx = c_vids.index[-5:]
                for col in ("title", "description", "domain"):
                    if col in v_alt.columns and col in donor_posts.columns:
                        v_alt.loc[target_idx, col] = donor_posts[col].values
            alt_types[cid] = "unrelated_replace"

    p_alt_full = agent.build_plan(brief1, c_alt_df, v_alt, pred_date, total_budget=budget, use_campaign_auditor=True)
    p_alt_noaudit = agent.build_plan(brief1, c_alt_df, v_alt, pred_date, total_budget=budget, use_campaign_auditor=False)

    def eval_altered(plan):
        sel_alt = [a for a in plan["selected_creators"] if a["channel_id"] in alt_types]
        clean_exp = sum(a["posts_bought"] * a["expected_views"] for a in plan["selected_creators"] if a["channel_id"] not in alt_types)
        alt_spend = sum(a["total_cost"] for a in sel_alt)
        return {
            "altered_selected_count": len(sel_alt),
            "altered_selected": [{"name": a["creator_name"], "type": alt_types[a["channel_id"]], "cost": a["total_cost"]} for a in sel_alt],
            "altered_spend": alt_spend,
            "clean_expected_views": clean_exp,
        }

    results["task3_20pct_alteration"] = {
        "eligible_count": len(elig_cids),
        "altered_count": len(alt_cids),
        "full_planner_with_auditor": eval_altered(p_alt_full),
        "planner_without_auditor": eval_altered(p_alt_noaudit),
    }

    # TASK 4: Controlled sensitivity experiments on c_full
    base_opt = solve_budget_allocation(c_full, budget=budget)
    base_sel = [(a["creator_name"], a["posts_bought"]) for a in base_opt["allocations"]]
    base_obj = sum(a["posts_bought"] * a["utility_per_post"] for a in base_opt["allocations"])

    c_sens_intel = [dict(c) for c in c_full]
    for c in c_sens_intel:
        if c["creator_name"] == "freefincal - Prudent DIY Investing (freefincal)":
            c["expected_views"] *= 1.40
            c["low_80_views"] *= 1.40
        elif c["creator_name"] == "TGR SUVO":
            c["expected_views"] *= 0.60
            c["low_80_views"] *= 0.50
        downside = max(0.0, c["expected_views"] - c["low_80_views"])
        c["utility_per_post"] = float(np.log1p(max(0.0, c["expected_views"] - 0.25 * downside)) * c["trend_boost"] * (c["trust_score"] / 100.0))
    opt_si = solve_budget_allocation(c_sens_intel, budget=budget)

    strongest_rej_name = p_full["strongest_rejected_candidates"][0]["creator_name"] if p_full["strongest_rejected_candidates"] else ""
    c_sens_intel2 = [dict(c) for c in c_full]
    for c in c_sens_intel2:
        if c["creator_name"] == strongest_rej_name:
            c["expected_views"] *= 1.50
            c["low_80_views"] *= 1.50
            downside = max(0.0, c["expected_views"] - c["low_80_views"])
            c["utility_per_post"] = float(np.log1p(max(0.0, c["expected_views"] - 0.25 * downside)) * c["trend_boost"] * (c["trust_score"] / 100.0))
    opt_si2 = solve_budget_allocation(c_sens_intel2, budget=budget)

    c_sens_trend_curr = [dict(c) for c in c_full]
    for c in c_sens_trend_curr:
        tb = float(np.clip(1.0 + 0.15 * (2.5 - 1.0), 0.85, 1.30))
        downside = max(0.0, c["expected_views"] - c["low_80_views"])
        c["trend_boost"] = tb
        c["utility_per_post"] = float(np.log1p(max(0.0, c["expected_views"] - 0.25 * downside)) * tb * (c["trust_score"] / 100.0))
    opt_st_curr = solve_budget_allocation(c_sens_trend_curr, budget=budget)

    c_sens_trend_dom = [dict(c) for c in c_full]
    for c in c_sens_trend_dom:
        g = 2.0 if c["domain"] == "News" else (0.5 if c["domain"] == "Gaming" else 1.0)
        tb = float(np.clip(1.0 + 0.15 * (g - 1.0), 0.85, 1.30))
        downside = max(0.0, c["expected_views"] - c["low_80_views"])
        c["trend_boost"] = tb
        c["utility_per_post"] = float(np.log1p(max(0.0, c["expected_views"] - 0.25 * downside)) * tb * (c["trust_score"] / 100.0))
    opt_st_dom = solve_budget_allocation(c_sens_trend_dom, budget=budget)

    c_sens_aud1 = [dict(c) for c in c_full]
    for c in c_sens_aud1:
        if c["creator_name"] == "Techno Gamerz":
            c["trust_score"] = 45.0
            downside = max(0.0, c["expected_views"] - c["low_80_views"])
            c["utility_per_post"] = float(np.log1p(max(0.0, c["expected_views"] - 0.25 * downside)) * c["trend_boost"] * 0.45)
    opt_sa1 = solve_budget_allocation(c_sens_aud1, budget=budget)

    c_sens_aud2 = [c for c in c_full if c["creator_name"] != "Techno Gamerz"]
    opt_sa2 = solve_budget_allocation(c_sens_aud2, budget=budget)

    results["task4_sensitivity"] = {
        "baseline": {"selected": base_sel, "obj": round(base_obj, 2)},
        "intel_swap_mid": {"selected": [(a["creator_name"], a["posts_bought"]) for a in opt_si["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_si["allocations"]), 2)},
        "intel_boost_rejected": {"boosted": strongest_rej_name, "selected": [(a["creator_name"], a["posts_bought"]) for a in opt_si2["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_si2["allocations"]), 2)},
        "trend_current_uniform_2_5": {"selected": [(a["creator_name"], a["posts_bought"]) for a in opt_st_curr["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_st_curr["allocations"]), 2)},
        "trend_domain_specific": {"selected": [(a["creator_name"], a["posts_bought"]) for a in opt_st_dom["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_st_dom["allocations"]), 2)},
        "auditor_trust_45": {"selected": [(a["creator_name"], a["posts_bought"]) for a in opt_sa1["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_sa1["allocations"]), 2)},
        "auditor_exclude_top": {"selected": [(a["creator_name"], a["posts_bought"]) for a in opt_sa2["allocations"]], "obj": round(sum(a["posts_bought"] * a["utility_per_post"] for a in opt_sa2["allocations"]), 2)},
    }

    # TASK 6: 5-date readiness
    five_dates = agent.config["five_evaluation_dates_utc"]
    five_res = []
    for d in five_dates:
        pf = agent.build_plan(brief1, creators, videos, d, total_budget=budget)
        pni = agent.build_plan(brief1, creators, videos, d, total_budget=budget, use_influencer_intel=False)
        pnt = agent.build_plan(brief1, creators, videos, d, total_budget=budget, use_trend_scout=False)
        pna = agent.build_plan(brief1, creators, videos, d, total_budget=budget, use_campaign_auditor=False)
        five_res.append({
            "date": d,
            "full_elig": pf["eligible_candidates_count"],
            "full_sel": [a["creator_name"] for a in pf["selected_creators"]],
            "full_spent": pf["total_expenditure"],
            "intel_changed_selection": [a["creator_name"] for a in pf["selected_creators"]] != [a["creator_name"] for a in pni["selected_creators"]],
            "trend_changed_selection": [a["creator_name"] for a in pf["selected_creators"]] != [a["creator_name"] for a in pnt["selected_creators"]],
            "audit_changed_selection": [a["creator_name"] for a in pf["selected_creators"]] != [a["creator_name"] for a in pna["selected_creators"]],
        })
    results["task6_five_dates"] = five_res

    out_path = BASE_DIR / "reports" / "planner" / "audit_planner_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
