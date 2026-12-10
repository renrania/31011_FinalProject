"""Checks that the dashboard's budget logic reproduces the existing pipeline.

Uses only files already committed in the repo, so it runs without the raw data:
    python -m pytest tests/
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))

from evaluate_model import evaluate_review_budget          # original, unchanged
from review_budget import rank_within_step, budget_summary  # dashboard version

PREDICTIONS = ROOT / "reports" / "final" / "final_holdout_predictions.csv"
BUDGET_REPORT = ROOT / "reports" / "final" / "final_review_budget_metrics.csv"

BUDGETS = [0.01, 0.02, 0.05, 0.07, 0.10, 0.125, 0.15, 0.20]


@pytest.fixture(scope="module")
def predictions():
    return pd.read_csv(PREDICTIONS)


def test_matches_original_function_at_any_budget(predictions):
    """Dashboard logic == evaluate_review_budget(), including non-report budgets."""
    original = evaluate_review_budget(
        predictions, predictions["actual_illicit"],
        predictions["illicit_score"], budgets=BUDGETS,
    )
    ranked = rank_within_step(predictions[["tx_id", "time_step", "actual_illicit", "illicit_score"]])
    ours = pd.DataFrame([budget_summary(ranked, b) for b in BUDGETS])

    cols = ["Transactions Reviewed", "Illicit Found", "Licit Reviewed", "Illicit Missed"]
    pd.testing.assert_frame_equal(original[cols], ours[cols], check_dtype=False)
    np.testing.assert_allclose(original[["Precision", "Recall", "Lift"]],
                               ours[["Precision", "Recall", "Lift"]])


def test_matches_committed_report(predictions):
    """Dashboard logic reproduces the Random Forest rows of the final report."""
    report = pd.read_csv(BUDGET_REPORT)
    report = report.loc[report["Model"] == "Random Forest"].reset_index(drop=True)

    ranked = rank_within_step(predictions[["tx_id", "time_step", "actual_illicit", "illicit_score"]])
    ours = pd.DataFrame([budget_summary(ranked, b) for b in report["Review Budget"]])

    assert ours["Transactions Reviewed"].tolist() == report["Transactions Reviewed"].tolist()
    assert ours["Illicit Found"].tolist() == report["Illicit Found"].tolist()


def test_matches_5pct_flag_in_predictions(predictions):
    """Selection at 5% equals the selected_for_review column written by compare_models.py."""
    from review_budget import select_for_review
    ranked = rank_within_step(predictions)
    assert (select_for_review(ranked, 0.05).astype(int) == ranked["selected_for_review"]).all()
