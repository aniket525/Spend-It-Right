import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


def solve_budget_allocation(
    candidates: list[dict],
    budget: float,
    min_creators: int = 4,
    max_million_creators: int = 2,
    max_posts_per_creator: int = 3,
    max_budget_share: float = 0.35,
    max_creators: int | None = None,
) -> dict:
    """
    Exact Mixed-Integer Linear Program (MILP) for Spend It Right budget allocation.
    Variables for n candidates:
      - p_0 .. p_{n-1}: integer posts in {0, ..., max_posts_per_creator}
      - y_0 .. y_{n-1}: binary selection indicator in {0, 1}
    """
    if isinstance(min_creators, bool) or not isinstance(min_creators, int) or min_creators < 1:
        raise ValueError(f"Invalid min_creators: {min_creators!r} must be an integer >= 1.")
    if isinstance(max_posts_per_creator, bool) or not isinstance(max_posts_per_creator, int) or not (1 <= max_posts_per_creator <= 3):
        raise ValueError(f"Invalid max_posts_per_creator: {max_posts_per_creator!r} must be an integer in [1, 3].")
    if max_creators is not None:
        if isinstance(max_creators, bool) or not isinstance(max_creators, int) or max_creators < min_creators:
            raise ValueError(f"Invalid max_creators: {max_creators!r} must be an integer >= min_creators ({min_creators}).")

    n = len(candidates)
    if n < min_creators:
        return {
            "feasible": False,
            "reason": f"Only {n} eligible candidates available; at least {min_creators} creators are required.",
            "allocations": [],
        }

    costs = np.array([float(c["price_per_post"]) for c in candidates], dtype=float)
    utilities = np.array([float(c["utility_per_post"]) for c in candidates], dtype=float)
    is_million = np.array([1.0 if int(c["subscribers"]) >= 1_000_000 else 0.0 for c in candidates], dtype=float)

    # Quick feasibility pre-check: sum of cheapest min_creators' 1-post costs <= budget
    sorted_costs = np.sort(costs)
    if float(np.sum(sorted_costs[:min_creators])) > budget:
        return {
            "feasible": False,
            "reason": f"Budget INR {budget:,.0f} is insufficient to back {min_creators} creators (minimum 1-post cost = INR {np.sum(sorted_costs[:min_creators]):,.0f}).",
            "allocations": [],
        }

    # Minimize -sum(utilities * p_i)
    c_obj = np.concatenate([-utilities, np.zeros(n, dtype=float)])
    integrality = np.ones(2 * n, dtype=int)

    max_spend_per_creator = max_budget_share * budget
    p_ub = np.array([
        min(max_posts_per_creator, int(np.floor(max_spend_per_creator / cost))) if cost > 0 else max_posts_per_creator
        for cost in costs
    ], dtype=float)
    lb = np.zeros(2 * n, dtype=float)
    ub = np.concatenate([p_ub, np.ones(n, dtype=float)])

    A_rows = []
    l_bounds = []
    u_bounds = []

    # 1. Total budget: sum(cost_i * p_i) <= budget
    row_budget = np.concatenate([costs, np.zeros(n)])
    A_rows.append(row_budget)
    l_bounds.append(-np.inf)
    u_bounds.append(budget)

    # 2. Creator count bounds: min_creators <= sum(y_i) <= max_creators (if provided)
    row_min_c = np.concatenate([np.zeros(n), np.ones(n)])
    A_rows.append(row_min_c)
    l_bounds.append(float(min_creators))
    u_bounds.append(float(max_creators) if max_creators is not None else np.inf)

    # 3. At most max_million_creators with >=1M subscribers: sum(is_million_i * y_i) <= 2
    row_mil = np.concatenate([np.zeros(n), is_million])
    A_rows.append(row_mil)
    l_bounds.append(-np.inf)
    u_bounds.append(float(max_million_creators))

    # 4. Linking constraints: p_i - max_posts_per_creator * y_i <= 0 and p_i - y_i >= 0
    for i in range(n):
        r1 = np.zeros(2 * n)
        r1[i] = 1.0
        r1[n + i] = -float(max_posts_per_creator)
        A_rows.append(r1)
        l_bounds.append(-np.inf)
        u_bounds.append(0.0)

        r2 = np.zeros(2 * n)
        r2[i] = 1.0
        r2[n + i] = -1.0
        A_rows.append(r2)
        l_bounds.append(0.0)
        u_bounds.append(np.inf)

    constraints = LinearConstraint(np.vstack(A_rows), l_bounds, u_bounds)
    res = milp(c=c_obj, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraints)

    if not res.success:
        return {
            "feasible": False,
            "reason": f"MILP solver could not find a feasible allocation under all constraints ({res.message}).",
            "allocations": [],
        }

    x = np.round(res.x).astype(int)
    allocations = []
    for i in range(n):
        posts = int(x[i])
        if posts > 0:
            c = dict(candidates[i])
            c["posts_bought"] = posts
            c["total_cost"] = posts * int(c["price_per_post"])
            c["total_expected_views"] = round(posts * float(c["expected_views"]), 2)
            c["total_low_80_views"] = round(posts * float(c["low_80_views"]), 2)
            c["total_high_80_views"] = round(posts * float(c["high_80_views"]), 2)
            allocations.append(c)

    return {
        "feasible": True,
        "reason": "Optimal feasible allocation found.",
        "allocations": allocations,
    }
