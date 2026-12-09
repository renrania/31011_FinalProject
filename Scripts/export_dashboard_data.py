"""Export the data files the dashboard reads.

This script does NOT modify or overwrite any existing pipeline output.
It reuses the existing functions (data loading, time split, preprocessing,
candidate model definitions) by import, retrains the four candidate models
on time steps 1-34, and writes everything to reports/dashboard/:

    holdout_scores_all_models.csv  holdout scores of all four models (long format)
    unknown_scores.csv             Random Forest scores for unlabeled txs, steps 35-49
    run_metadata.json              run time, git commit, row counts, consistency check

Consistency check: the Random Forest holdout scores produced here are compared
against reports/final/final_holdout_predictions.csv. If they differ (e.g. a
different scikit-learn version), the result is recorded in run_metadata.json
and printed as a warning, so nobody mistakes dashboard numbers for report numbers.

Run from the repository root or the Scripts folder:
    python Scripts/export_dashboard_data.py
"""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from train_model import load_data, prepare_time_split, build_preprocessor
from compare_models import build_candidate_models, FINAL_MODEL_NAME
from review_budget import rank_within_step


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FINAL_REPORT_FILE = PROJECT_ROOT / "reports" / "final" / "final_holdout_predictions.csv"
OUTPUT_DIR = PROJECT_ROOT / "reports" / "dashboard"

HOLDOUT_STEPS = (35, 49)


def train_and_score(models, train, holdout, feature_columns):
    X_train = train[feature_columns]
    y_train = (train["class"] == 1).astype(int)

    base = holdout[["tx_id", "time_step"]].copy()
    base["actual_illicit"] = (holdout["class"] == 1).astype(int).values

    frames = []
    for name, model in models.items():
        print(f"Training {name} ...")
        model.fit(X_train, y_train)

        frame = base.copy()
        frame["model"] = name
        frame["illicit_score"] = model.predict_proba(holdout[feature_columns])[:, 1]
        frames.append(frame)

    return pd.concat(frames, ignore_index=True)


def check_against_final_report(scores):
    """Compare this run's Random Forest scores with the committed report."""
    if not FINAL_REPORT_FILE.is_file():
        return {"status": "skipped", "reason": f"{FINAL_REPORT_FILE.name} not found"}

    report = pd.read_csv(FINAL_REPORT_FILE)[["tx_id", "illicit_score"]]
    ours = scores.loc[scores["model"] == FINAL_MODEL_NAME, ["tx_id", "illicit_score"]]

    merged = report.merge(ours, on="tx_id", how="outer",
                          suffixes=("_report", "_dashboard"), indicator=True)

    if (merged["_merge"] != "both").any():
        return {"status": "mismatch", "reason": "different transaction sets"}

    max_diff = float((merged["illicit_score_report"]
                      - merged["illicit_score_dashboard"]).abs().max())

    status = "match" if max_diff < 1e-9 else "mismatch"
    return {"status": status, "max_abs_score_diff": max_diff}


def score_unknown(final_model, data, feature_columns):
    """Score unlabeled transactions in the holdout period.

    Rows that would break the existing preprocessing assumptions (missing
    anonymous features, or negative values in log-transformed features)
    are excluded and counted, instead of stopping the script.
    """
    unknown = data.loc[
        (data["class"] == 3)
        & data["time_step"].between(*HOLDOUT_STEPS)
    ].copy()

    anonymous_columns = [c for c in feature_columns
                         if c.startswith(("local_feature_", "aggregate_feature_"))]
    log_columns = [c for c in feature_columns
                   if c not in anonymous_columns and c != "fees"]

    bad_rows = (unknown[anonymous_columns].isna().any(axis=1)
                | unknown[log_columns].lt(0).any(axis=1))

    if bad_rows.any():
        print(f"WARNING: {int(bad_rows.sum()):,} unlabeled transactions excluded "
              "(missing anonymous features or negative log-feature values).")

    usable = unknown.loc[~bad_rows]

    queue = usable[["tx_id", "time_step"]].copy()
    queue["illicit_score"] = final_model.predict_proba(usable[feature_columns])[:, 1]
    queue = rank_within_step(queue)

    return queue, int(bad_rows.sum())


def get_git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT, text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    data = load_data()
    train, holdout, feature_columns = prepare_time_split(data)
    preprocessor = build_preprocessor(train, holdout, feature_columns)
    models = build_candidate_models(preprocessor)

    # 1. Holdout scores for all four models
    scores = train_and_score(models, train, holdout, feature_columns)
    scores.to_csv(OUTPUT_DIR / "holdout_scores_all_models.csv", index=False)

    # 2. Does this run reproduce the report?
    consistency = check_against_final_report(scores)
    if consistency["status"] == "match":
        print("Consistency check passed: Random Forest scores match the final report.")
    else:
        print(f"WARNING: consistency check {consistency['status']}: {consistency}")

    # 3. Review queue for unlabeled transactions
    queue, n_excluded = score_unknown(models[FINAL_MODEL_NAME], data, feature_columns)
    queue.to_csv(OUTPUT_DIR / "unknown_scores.csv", index=False)

    # 4. Metadata for the dashboard header
    rf = models[FINAL_MODEL_NAME].named_steps["classifier"]
    metadata = {
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": get_git_commit(),
        "final_model": FINAL_MODEL_NAME,
        "final_model_params": {k: v for k, v in rf.get_params().items()
                               if isinstance(v, (int, float, str, bool, type(None)))},
        "candidate_models": list(models.keys()),
        "train_rows": int(len(train)),
        "holdout_rows": int(len(holdout)),
        "holdout_illicit": int((holdout["class"] == 1).sum()),
        "holdout_illicit_prevalence": float((holdout["class"] == 1).mean()),
        "unknown_rows_scored": int(len(queue)),
        "unknown_rows_excluded": n_excluded,
        "budget_rule": "top ceil(budget * n) transactions within each time step",
        "consistency_with_final_report": consistency,
    }
    with open(OUTPUT_DIR / "run_metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)

    print(f"\nDashboard data written to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
