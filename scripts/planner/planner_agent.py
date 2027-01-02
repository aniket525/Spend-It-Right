import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "campaign_auditor"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_cold_start"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from influencer_intel_agent import InfluencerIntelAgent
from v2_router_adapter import InfluencerIntelV2RouterAgent, resolve_target_duration
from trend_scout_agent import TrendScoutAgent
from topic_mapper import load_frozen_topics, build_topic_hit_matrix
from campaign_auditor_agent import CampaignAuditorAgent
from rate_card import get_rate_card_price
from eligibility import filter_eligible_creators, match_brief_topics
from optimizer import solve_budget_allocation
from baselines import run_most_followed_baseline, run_planner_baseline


class PlannerAgent:
    """
    Stage 7 Spend It Right Planner Agent.
    Combines Influencer Intel, Trend Scout, and Campaign Auditor outputs
    under exact MILP budget constraints.
    """

    def __init__(
        self,
        config_path: Path = BASE_DIR / "models" / "planner" / "planner_config.json",
        use_v2_router: bool = False,
    ):
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.use_v2_router = bool(use_v2_router)
        self.intel_agent = InfluencerIntelV2RouterAgent() if self.use_v2_router else InfluencerIntelAgent()
        self.trend_agent = TrendScoutAgent()
        self.auditor_agent = CampaignAuditorAgent()

    def build_plan(
        self,
        campaign_brief: dict,
        creators_df: pd.DataFrame,
        videos_df: pd.DataFrame,
        prediction_date: str,
        total_budget: float = 1_000_000.0,
        duration_days: int = 28,
        target_domain: str | None = None,
        audience_requirements: str | None = None,
        restrictions: list[str] | None = None,
        use_influencer_intel: bool = True,
        use_trend_scout: bool = True,
        use_campaign_auditor: bool = True,
        max_creators: int | None = None,
        exact_creators: int | None = None,
        max_posts_per_creator: int | None = None,
        min_trust_score: float | None = None,
    ) -> dict:
        # 1. Input validation
        if not isinstance(campaign_brief, dict) or not campaign_brief.get("topics"):
            raise ValueError("Invalid campaign_brief: must be a dict with non-empty 'topics'.")
        if total_budget is None or isinstance(total_budget, bool) or float(total_budget) <= 0:
            raise ValueError(f"Invalid total_budget: {total_budget!r} must be > 0.")
        if duration_days is None or int(duration_days) <= 0:
            raise ValueError(f"Invalid duration_days: {duration_days!r} must be > 0.")
        pred_dt = pd.to_datetime(prediction_date, utc=True, errors="coerce")
        if pd.isna(pred_dt):
            raise ValueError(f"Invalid prediction_date: {prediction_date!r}")

        c_cfg = self.config["constraints"]
        min_creators_cfg = int(c_cfg["min_creators"])
        cfg_max_posts = int(c_cfg["max_posts_per_creator"])

        # Validate user-provided limits strictly (never silently ignore invalid values)
        if max_posts_per_creator is None:
            effective_max_posts = cfg_max_posts
        elif isinstance(max_posts_per_creator, bool) or not isinstance(max_posts_per_creator, int) or not (1 <= max_posts_per_creator <= cfg_max_posts):
            raise ValueError(f"Invalid max_posts_per_creator: {max_posts_per_creator!r} must be an integer in [1, {cfg_max_posts}].")
        else:
            effective_max_posts = max_posts_per_creator

        if exact_creators is not None:
            if isinstance(exact_creators, bool) or not isinstance(exact_creators, int) or exact_creators < min_creators_cfg:
                raise ValueError(f"Invalid exact_creators: {exact_creators!r} must be an integer >= {min_creators_cfg}.")
            min_creators_cfg = exact_creators
            effective_max_creators = exact_creators
        elif max_creators is not None:
            if isinstance(max_creators, bool) or not isinstance(max_creators, int) or max_creators < min_creators_cfg:
                raise ValueError(f"Invalid max_creators: {max_creators!r} must be an integer >= min_creators ({min_creators_cfg}).")
            effective_max_creators = max_creators
        else:
            effective_max_creators = None

        if min_trust_score is not None:
            if isinstance(min_trust_score, bool):
                raise ValueError(f"Invalid min_trust_score: {min_trust_score!r} must be numeric in [0, 100].")
            try:
                user_min_trust = float(min_trust_score)
            except (TypeError, ValueError):
                raise ValueError(f"Invalid min_trust_score: {min_trust_score!r} must be numeric in [0, 100].")
            if not np.isfinite(user_min_trust) or user_min_trust < 0.0 or user_min_trust > 100.0:
                raise ValueError(f"Invalid min_trust_score: {min_trust_score!r} must be finite and in [0, 100].")
        else:
            user_min_trust = None

        brief = dict(campaign_brief)
        if restrictions:
            brief["avoid"] = list(set(brief.get("avoid", []) + list(restrictions)))

        # 2. Candidate eligibility (fixed competition rule)
        elig_df, pre_rejected = filter_eligible_creators(
            creators_df, videos_df, brief, pred_dt,
            min_posts_prev_28d=3, min_earlier_posts_7d_lag=10,
        )

        # 3. Trend Scout predictions (strictly < pred_dt)
        trend_out = None
        topic_growth_map = {}
        topics_df = load_frozen_topics(BASE_DIR / "models" / "trend_scout" / "frozen_topics.csv")
        non_boilerplate_topics = topics_df[topics_df["topic_type"].isin(["domain", "keyword_group"])].copy()
        agent_failures = []
        if use_trend_scout:
            try:
                trend_out = self.trend_agent.predict(pred_dt.isoformat())
                for t in trend_out["all_eligible_topics"]:
                    topic_growth_map[t["topic_id"]] = {
                        "topic_id": t["topic_id"],
                        "topic_name": t["topic_name"],
                        "topic_type": t["topic_type"],
                        "predicted_growth": float(t["predicted_growth"]),
                    }
            except Exception as exc:
                agent_failures.append(f"TrendScout failed: {exc}")

        # 4. Collect Influencer Intel & Campaign Auditor outputs per eligible creator
        v = videos_df.copy()
        v["published_dt"] = pd.to_datetime(v["published_at"], utc=True, errors="coerce")
        v_hist = v[v["published_dt"] < pred_dt]

        candidates = []
        rejected = list(pre_rejected)
        recency_rejected_count = sum(1 for r in pre_rejected if r.get("stage") == "recency")
        history_rejected_count = sum(1 for r in pre_rejected if r.get("stage") == "history")
        topic_rejected_count = sum(1 for r in pre_rejected if r.get("stage") == "topic")
        auditor_rejected_count = 0
        params = self.config["objective_parameters"]
        lam = float(params["risk_aversion_lambda"])
        alpha = float(params["trend_boost_alpha"])
        low_trust_thresh = float(params["low_trust_threshold"])
        effective_min_trust = max(low_trust_thresh, user_min_trust) if user_min_trust is not None else low_trust_thresh
        rejected_by_trust = 0

        brief_topics = [str(t).strip().lower() for t in brief.get("topics", [])]
        sample_title = " ".join(brief_topics) if brief_topics else "campaign post"

        for _, crow in elig_df.iterrows():
            cid = str(crow["channel_id"]).strip()
            cname = crow["creator_name"]
            dom = str(crow["domain"])
            subs = int(crow["subscribers"])
            band, price = get_rate_card_price(subs)

            c_hist = v_hist[v_hist["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt")
            hist_records = c_hist.to_dict(orient="records")

            # Compute usual_views (median of latest 10 posts >=7d prior)
            all_lag_posts = c_hist[c_hist["published_dt"] <= pred_dt - pd.Timedelta(days=7)]
            lag_posts = all_lag_posts.tail(10)
            usual_views = float(np.median(pd.to_numeric(lag_posts["views"], errors="coerce").values))

            # Causal video duration resolution (never hard-code 300.0s!)
            if "duration_seconds" in all_lag_posts.columns:
                dur_elig = pd.DataFrame({
                    "duration_sec_num": pd.to_numeric(all_lag_posts["duration_seconds"], errors="coerce")
                })
            else:
                dur_elig = pd.DataFrame()
            req_dur = brief.get("target_duration_seconds")
            resolved_dur, dur_source = resolve_target_duration(req_dur, dur_elig)
            dur_arg = None if np.isnan(resolved_dur) else resolved_dur

            # A. Influencer Intel
            intel_meta = {}
            if use_influencer_intel:
                try:
                    # Pass unresolved req_dur to v2 adapter so it emits accurate duration_source
                    intel_res = self.intel_agent.predict(
                        creator_history=hist_records,
                        prediction_date=pred_dt.isoformat(),
                        domain=dom,
                        title=sample_title,
                        description=brief.get("goal", ""),
                        duration_seconds=req_dur if self.use_v2_router else dur_arg,
                    )
                    if intel_res.get("expected_views") is None:
                        raise ValueError(intel_res.get("history_disclosure", "Insufficient history for view prediction."))
                    exp_views = float(intel_res["expected_views"])
                    low_views = float(intel_res["low_80_views"])
                    high_views = float(intel_res["high_80_views"])
                    rel_perf = float(intel_res["predicted_target"])
                    if self.use_v2_router:
                        intel_meta = {
                            "model_used": intel_res["model_used"],
                            "eligible_previous_post_count": intel_res["eligible_previous_post_count"],
                            "reliability_tier": intel_res["reliability_tier"],
                            "history_disclosure": intel_res["history_disclosure"],
                            "predicted_result": round(float(intel_res["predicted_result"]), 5),
                            "low_80": round(float(intel_res["low_80"]), 5),
                            "high_80": round(float(intel_res["high_80"]), 5),
                            "duration_source": intel_res["duration_source"],
                        }
                    else:
                        intel_meta = {
                            "model_used": "influencer_intel_v1",
                            "eligible_previous_post_count": len(all_lag_posts),
                            "reliability_tier": "full_history" if len(all_lag_posts) >= 10 else "legacy_v1",
                            "history_disclosure": f"Legacy Influencer Intel v1 ({len(all_lag_posts)} eligible earlier posts).",
                            "predicted_result": round(rel_perf, 5),
                            "duration_source": dur_source,
                        }
                except Exception as exc:
                    agent_failures.append(f"InfluencerIntel failed for {cname}: {exc}")
                    rejected.append({"channel_id": cid, "creator_name": cname, "reason": f"InfluencerIntel failure: {exc}"})
                    continue
            else:
                exp_views = usual_views
                low_views = usual_views * 0.5
                high_views = usual_views * 1.5
                rel_perf = 0.0
                intel_meta = {
                    "model_used": "disabled_usual_baseline",
                    "eligible_previous_post_count": len(all_lag_posts),
                    "reliability_tier": "baseline",
                    "history_disclosure": "Influencer Intel disabled; using usual median views baseline.",
                    "predicted_result": 0.0,
                    "duration_source": dur_source,
                }

            # B. Campaign Auditor
            if use_campaign_auditor:
                try:
                    audit_res = self.auditor_agent.audit(
                        creator_info=crow.to_dict(),
                        post_history=hist_records,
                        campaign_brief=brief,
                        prediction_date=pred_dt.isoformat(),
                    )
                    trust_score = float(audit_res["trust_assessment"]["trust_score"])
                    trust_cat = audit_res["trust_assessment"]["trust_category"]
                    anomalies = audit_res["trust_assessment"]["anomalies_detected"]
                    suitable = bool(audit_res["campaign_suitability"]["is_suitable"])
                    avoid_hits = list(audit_res["campaign_suitability"].get("avoid_hits", []))
                except Exception as exc:
                    agent_failures.append(f"CampaignAuditor failed for {cname}: {exc}")
                    auditor_rejected_count += 1
                    rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor", "reason": f"CampaignAuditor failure: {exc}"})
                    continue

                # Preserve avoid-term exclusions strictly; allow category-relevant multi-word matches
                # already verified by eligibility.match_brief_topics() so the auditor doesn't double-reject them.
                has_elig_topic_match = bool(crow.get("topic_match_types"))
                if not suitable and (avoid_hits or not has_elig_topic_match):
                    auditor_rejected_count += 1
                    rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor", "reason": f"CampaignAuditor unsuitable: {audit_res['campaign_suitability']['reasons']}"})
                    continue
                n_anoms = 0 if anomalies == ["None"] else len(anomalies)
                # Always hard-enforce an explicit user-provided min_trust_score (P0-3 contract).
                if user_min_trust is not None and trust_score < effective_min_trust:
                    rejected_by_trust += 1
                    auditor_rejected_count += 1
                    rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor", "reason": f"Low trust score ({trust_score:.1f} < {effective_min_trust:.1f}): {anomalies}"})
                    continue
                # Under the default auditor threshold, hard-reject multi-signal compromised creators,
                # while allowing single-signal borderline creators (e.g., organic viral surge or hiatus)
                # to enter MILP heavily penalized by trust_factor = trust_score / 100.
                if user_min_trust is None and trust_score < low_trust_thresh and n_anoms >= 2:
                    rejected_by_trust += 1
                    auditor_rejected_count += 1
                    rejected.append({"channel_id": cid, "creator_name": cname, "stage": "auditor", "reason": f"Multi-signal low trust ({trust_score:.1f} < {low_trust_thresh:.1f}, {n_anoms} signals): {anomalies}"})
                    continue
                trust_factor = trust_score / 100.0
            else:
                trust_score = 100.0
                trust_cat = "NOT_AUDITED"
                anomalies = ["Auditor disabled"]
                trust_factor = 1.0

            # C. Trend Scout boost (strictly creator-specific frozen topic matching on history < pred_dt)
            matched_growth = 1.0
            matched_topic_details = []
            trend_reason = "Trend Scout disabled"
            if use_trend_scout:
                if not topic_growth_map:
                    trend_reason = "No eligible Trend Scout topics available on prediction_date"
                else:
                    c_hits = build_topic_hit_matrix(c_hist, non_boilerplate_topics)
                    total_hits = 0
                    weighted_growth_sum = 0.0
                    for _, trow in non_boilerplate_topics.iterrows():
                        tid = trow["topic_id"]
                        if tid not in topic_growth_map:
                            continue
                        h_cnt = int(c_hits[tid].sum())
                        if h_cnt > 0:
                            g_val = topic_growth_map[tid]["predicted_growth"]
                            matched_topic_details.append({
                                "topic_id": tid,
                                "topic_name": trow["topic_name"],
                                "hit_count": h_cnt,
                                "predicted_growth": round(g_val, 4),
                            })
                            weighted_growth_sum += h_cnt * g_val
                            total_hits += h_cnt
                    if total_hits > 0:
                        matched_growth = weighted_growth_sum / total_hits
                        matched_topic_details.sort(key=lambda x: x["hit_count"], reverse=True)
                        trend_reason = f"Matched {len(matched_topic_details)} creator topic(s) across {total_hits} historical post hits"
                    else:
                        trend_reason = "No eligible domain/keyword_group frozen topics matched in creator history < pred_dt"

            b_lo, b_hi = params["trend_boost_bounds"]
            trend_boost = float(np.clip(1.0 + alpha * (matched_growth - 1.0), b_lo, b_hi))

            downside = max(0.0, exp_views - low_views)
            risk_adj_views = max(0.0, exp_views - lam * downside)
            # Linear expected-value reach aligns the additive MILP objective with total campaign views across rate-card tiers
            utility_per_post = float(risk_adj_views * trend_boost * trust_factor)

            candidates.append({
                "channel_id": cid,
                "creator_name": cname,
                "domain": dom,
                "subscribers": subs,
                "rate_card_band": band,
                "price_per_post": price,
                "usual_views": round(usual_views, 2),
                "expected_views": round(exp_views, 2),
                "low_80_views": round(low_views, 2),
                "high_80_views": round(high_views, 2),
                "predicted_relative_perf": round(rel_perf, 4),
                **intel_meta,
                "trust_score": round(trust_score, 2),
                "trust_category": trust_cat,
                "anomalies": anomalies,
                "trend_boost": round(trend_boost, 4),
                "trend_diagnostics": {
                    "channel_id": cid,
                    "creator_name": cname,
                    "domain": dom,
                    "matched_topics": matched_topic_details,
                    "matched_growth": round(matched_growth, 4),
                    "trend_boost": round(trend_boost, 4),
                    "reason": trend_reason,
                },
                "risk_adjusted_views": round(risk_adj_views, 2),
                "utility_per_post": round(utility_per_post, 6),
                "selection_reason": (
                    f"Expected {exp_views:,.0f} views/post (80% CI [{low_views:,.0f}, {high_views:,.0f}]), "
                    f"trust={trust_score:.1f} ({trust_cat}), trend_boost={trend_boost:.3f}, cost=INR {price:,}/post."
                ),
            })

        # 5. Solve exact MILP
        opt_res = solve_budget_allocation(
            candidates,
            budget=float(total_budget),
            min_creators=min_creators_cfg,
            max_million_creators=int(c_cfg["max_million_plus_creators"]),
            max_posts_per_creator=effective_max_posts,
            max_budget_share=float(c_cfg["max_budget_share_per_creator"]),
            max_creators=effective_max_creators,
        )
        status_reason = opt_res["reason"]
        if not opt_res["feasible"] and rejected_by_trust > 0:
            if len(candidates) < min_creators_cfg:
                status_reason = (
                    f"Only {len(candidates)} eligible candidates remained after filtering "
                    f"({rejected_by_trust} creator(s) excluded for trust_score < {effective_min_trust:.1f}); "
                    f"at least {min_creators_cfg} creators are required."
                )
            else:
                status_reason = (
                    f"Infeasible after trust filtering ({rejected_by_trust} creator(s) excluded for "
                    f"trust_score < {effective_min_trust:.1f}; {len(candidates)} remained): {opt_res['reason']}"
                )

        selected_cids = {a["channel_id"] for a in opt_res.get("allocations", [])}
        strongest_rejected = sorted(
            [c for c in candidates if c["channel_id"] not in selected_cids],
            key=lambda c: c["utility_per_post"],
            reverse=True,
        )[:5]

        applied_limits = {
            "min_creators": min_creators_cfg,
            "max_creators": effective_max_creators,
            "max_posts_per_creator": effective_max_posts,
            "min_trust_score": user_min_trust,
            "effective_min_trust_score": effective_min_trust if use_campaign_auditor else None,
            "max_million_plus_creators": int(c_cfg["max_million_plus_creators"]),
            "max_budget_share_per_creator": float(c_cfg["max_budget_share_per_creator"]),
        }

        total_spent = sum(a["total_cost"] for a in opt_res.get("allocations", []))
        return {
            "feasible": opt_res["feasible"],
            "status_reason": status_reason,
            "prediction_date": pred_dt.isoformat(),
            "total_budget": float(total_budget),
            "total_expenditure": float(total_spent),
            "remaining_budget": float(total_budget - total_spent),
            "eligible_candidates_count": len(candidates),
            "applied_limits": applied_limits,
            "selected_creators": opt_res.get("allocations", []),
            "strongest_rejected_candidates": strongest_rejected,
            "pre_rejected_count": len(rejected),
            "recency_rejected_count": recency_rejected_count,
            "history_rejected_count": history_rejected_count,
            "topic_rejected_count": topic_rejected_count,
            "auditor_rejected_count": auditor_rejected_count,
            "final_eligible_count": len(candidates),
            "sample_rejected_reasons": rejected[:5],
            "agent_failures": agent_failures,
            "uncertainties_and_change_triggers": [
                "80% view intervals reflect tuning-calibrated residual uncertainty; wide intervals reduce risk-adjusted score.",
                "Adding creator-specific conversion/pricing data or multi-timestamp growth snapshots could shift allocations.",
            ],
            "ablation_flags": {
                "use_influencer_intel": use_influencer_intel,
                "use_trend_scout": use_trend_scout,
                "use_campaign_auditor": use_campaign_auditor,
            },
        }
