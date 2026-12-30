from optimizer import solve_budget_allocation


def run_most_followed_baseline(candidates: list[dict], budget: float) -> dict:
    """
    Official Most-Followed Baseline (PDF Page 15):
    Sort eligible creators by subscribers descending. Buy 1 post per creator skipping
    limit violations; repeat up to 3 posts per creator while budget remains.
    """
    ordered = sorted(candidates, key=lambda c: int(c["subscribers"]), reverse=True)
    posts_by_cid = {c["channel_id"]: 0 for c in ordered}
    million_selected = set()
    spent = 0.0
    max_per_creator = 0.35 * budget

    for _round in range(3):
        bought_any = False
        for c in ordered:
            cid = c["channel_id"]
            if posts_by_cid[cid] >= 3:
                continue
            price = float(c["price_per_post"])
            if spent + price > budget:
                continue
            if (posts_by_cid[cid] + 1) * price > max_per_creator:
                continue
            if int(c["subscribers"]) >= 1_000_000 and cid not in million_selected and len(million_selected) >= 2:
                continue
            posts_by_cid[cid] += 1
            spent += price
            if int(c["subscribers"]) >= 1_000_000:
                million_selected.add(cid)
            bought_any = True
        if not bought_any:
            break

    allocations = []
    for c in ordered:
        p = posts_by_cid[c["channel_id"]]
        if p > 0:
            rec = dict(c)
            rec["posts_bought"] = p
            rec["total_cost"] = p * int(c["price_per_post"])
            allocations.append(rec)

    feasible = len(allocations) >= 4 and spent <= budget
    return {
        "feasible": feasible,
        "total_spent": spent,
        "remaining_budget": budget - spent,
        "allocations": allocations,
    }


def run_planner_baseline(candidates: list[dict], budget: float) -> dict:
    """
    Official Planner Baseline (PDF Page 15):
    Same MILP limits, using usual_views instead of Influencer Intel predictions
    and leaving out Trend Scout and Campaign Auditor.
    """
    base_cands = []
    for c in candidates:
        b = dict(c)
        usual = float(c["usual_views"])
        b["expected_views"] = usual
        b["utility_per_post"] = usual
        base_cands.append(b)
    res = solve_budget_allocation(base_cands, budget=budget)
    spent = sum(float(a["total_cost"]) for a in res["allocations"])
    return {
        "feasible": res["feasible"],
        "reason": res["reason"],
        "total_spent": spent,
        "remaining_budget": budget - spent,
        "allocations": res["allocations"],
    }
