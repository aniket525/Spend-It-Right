import numpy as np
import pandas as pd


def generate_altered_draw(
    videos_df: pd.DataFrame,
    creators_df: pd.DataFrame,
    rng: np.random.Generator,
    sample_size: int = 50,
) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    """
    Create one isolated 50-creator evaluation draw with 10 altered creators:
    - 3 creators: multiply views/likes/comments by 5 in a random 2-week period (>=2 posts)
    - 3 creators: delete all posts in one continuous stretch covering 1/3 of history
    - 4 creators: replace last 5 posts with posts from a creator on an unrelated domain
    Never modifies the input DataFrames.
    """
    eligible_cids = []
    for cid, grp in videos_df.groupby("channel_id"):
        g = grp.sort_values("published_dt")
        dates = g["published_dt"].tolist()
        if len(g) >= 15 and any((dates[i + 1] - dates[i]).days <= 14 for i in range(len(dates) - 1)):
            eligible_cids.append(cid)

    chosen_50 = rng.choice(eligible_cids, size=sample_size, replace=False).tolist()
    altered_10 = rng.choice(chosen_50, size=10, replace=False).tolist()

    dom_by_cid = dict(zip(creators_df["channel_id"], creators_df["domain"]))
    all_cids_list = list(dom_by_cid.keys())

    draw_histories = {}
    ground_truth = {cid: "unaltered" for cid in chosen_50}

    for idx, cid in enumerate(chosen_50):
        c_df = videos_df[videos_df["channel_id"] == cid].sort_values("published_dt").copy().reset_index(drop=True)
        if cid not in altered_10:
            draw_histories[cid] = c_df
            continue

        alt_pos = altered_10.index(cid)
        if alt_pos < 3:
            # Type 1: Multiply every result by 5 in a random 2-week period with >=2 posts
            dates = c_df["published_dt"].tolist()
            valid_starts = [
                i for i in range(len(dates))
                if sum(1 for j in range(i, len(dates)) if (dates[j] - dates[i]).days <= 14) >= 2
            ]
            s_idx = int(rng.choice(valid_starts))
            w_end = dates[s_idx] + pd.Timedelta(days=14)
            mask = (c_df["published_dt"] >= dates[s_idx]) & (c_df["published_dt"] <= w_end)
            for col in ("views", "likes", "comments"):
                if col in c_df.columns:
                    c_df.loc[mask, col] = c_df.loc[mask, col] * 5
            ground_truth[cid] = "multiplier_5x"

        elif alt_pos < 6:
            # Type 2: Delete all posts in one continuous stretch covering 1/3 of history
            n = len(c_df)
            del_len = max(1, n // 3)
            # Choose interior start so deletion creates a visible gap
            max_start = max(1, n - del_len - 1)
            del_start = int(rng.integers(1, max_start + 1))
            keep_mask = np.ones(n, dtype=bool)
            keep_mask[del_start:del_start + del_len] = False
            c_df = c_df[keep_mask].reset_index(drop=True)
            ground_truth[cid] = "continuous_delete"

        else:
            # Type 3: Replace last 5 posts with posts from a creator on an unrelated domain
            my_dom = dom_by_cid.get(cid, "")
            vc = videos_df.groupby("channel_id").size()
            unrelated_cids = [
                other for other in all_cids_list
                if dom_by_cid.get(other, "") != my_dom and other != cid and vc.get(other, 0) >= 5
            ]
            donor_cid = str(rng.choice(unrelated_cids))
            donor_posts = videos_df[videos_df["channel_id"] == donor_cid].sort_values("published_dt").tail(5).copy()
            # Keep original timestamps & channel_id of the last 5 slots, replace content/topic
            for col in ("title", "description", "domain"):
                if col in c_df.columns and col in donor_posts.columns:
                    c_df.loc[c_df.index[-5:], col] = donor_posts[col].values
            ground_truth[cid] = "unrelated_replace"

        draw_histories[cid] = c_df

    return draw_histories, ground_truth
