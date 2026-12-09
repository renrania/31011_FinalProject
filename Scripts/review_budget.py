"""Review-budget selection logic for the dashboard.

Mirrors the ranking rule in evaluate_model.evaluate_review_budget()
(sort by score within each time step, tie-break by tx_id, review the
top ceil(budget * n) transactions of each step) but also returns WHICH
transactions are selected, which the dashboard needs for the review queue.

evaluate_model.py is intentionally left untouched. The test in
tests/test_review_budget.py checks that both give identical results.
"""

import numpy as np
import pandas as pd


def rank_within_step(df: pd.DataFrame, score_col: str = "illicit_score") -> pd.DataFrame:
    ranked = df.sort_values(
        ["time_step", score_col, "tx_id"],
        ascending=[True, False, True],
    ).reset_index(drop=True)

    ranked["rank_within_step"] = ranked.groupby("time_step").cumcount() + 1
    ranked["step_size"] = ranked.groupby("time_step")["tx_id"].transform("size")
    return ranked


def select_for_review(ranked: pd.DataFrame, budget: float) -> pd.Series:
    """Boolean mask: transaction is inside the top `budget` share of its time step."""
    review_limit = np.ceil(budget * ranked["step_size"]).astype(int)
    return ranked["rank_within_step"] <= review_limit


def budget_summary(ranked: pd.DataFrame, budget: float) -> dict:
    """Same metrics as evaluate_review_budget(), for one budget."""
    reviewed = ranked.loc[select_for_review(ranked, budget)]
    total = len(ranked)
    total_illicit = int(ranked["actual_illicit"].sum())
    found = int(reviewed["actual_illicit"].sum())
    precision = found / len(reviewed)
    return {
        "Review Budget": budget,
        "Transactions Reviewed": len(reviewed),
        "Illicit Found": found,
        "Licit Reviewed": len(reviewed) - found,
        "Illicit Missed": total_illicit - found,
        "Precision": precision,
        "Recall": found / total_illicit,
        "Lift": precision / (total_illicit / total),
    }
