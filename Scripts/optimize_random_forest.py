from pathlib import Path
from itertools import product
from time import perf_counter

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier

from train_model import (
    load_data,
    prepare_time_split,
    build_preprocessor,
)

from evaluate_model import (
    evaluate_performance,
    evaluate_review_budget,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

REPORT_DIR = (
    PROJECT_ROOT / "reports" / "random_forest"
)

REPORT_DIR.mkdir(parents=True, exist_ok=True)


N_ESTIMATORS = 200

MAX_DEPTHS = [10, 20, None]

MIN_SAMPLES_LEAF = [1, 5, 10]

CLASS_WEIGHTS = [None, "balanced"]

RANDOM_STATE = 42

def tune_random_forest(
    preprocessor,
    X_train,
    y_train,
    X_validation,
    y_validation,
    validation
):

    combinations = list(
        product(
            MAX_DEPTHS,
            MIN_SAMPLES_LEAF,
            CLASS_WEIGHTS
        )
    )

    results = []

    total_models = len(combinations)

    for i, (depth, leaf, weight) in enumerate(
        combinations, start=1
    ):

        print(
            f"\nTraining Random Forest "
            f"{i}/{total_models}"
        )

        print(
            f"max_depth={depth}, "
            f"min_samples_leaf={leaf}, "
            f"class_weight={weight}"
        )

        model = Pipeline(
            steps=[
                (
                    "preprocessor",
                    clone(preprocessor)
                ),
                (
                    "classifier",
                    RandomForestClassifier(
                        n_estimators=N_ESTIMATORS,
                        max_depth=depth,
                        min_samples_leaf=leaf,
                        class_weight=weight,
                        max_features="sqrt",
                        random_state=RANDOM_STATE,
                        n_jobs=-1
                    )
                )
            ]
        )

        # Train the candidate model
        start_time = perf_counter()

        model.fit(X_train, y_train)

        training_time = (
            perf_counter() - start_time
        )

        # Generate validation risk scores
        y_scores = model.predict_proba(
            X_validation
        )[:, 1]

        # Standard performance metrics
        metrics, _ = evaluate_performance(
            y_validation,
            y_scores,
            threshold=0.5
        )

        # Review budget performance
        budget_results = evaluate_review_budget(
            validation,
            y_validation,
            y_scores,
            budgets=(0.05,)
        )

        budget_5 = budget_results.iloc[0]

        result = {
            "N Estimators": N_ESTIMATORS,
            "Max Depth": (
                "None" if depth is None else str(depth)
            ),
            "Min Samples Leaf": leaf,
            "Class Weight": (
                "None" if weight is None else weight
            ),
            "ROC-AUC": metrics["ROC-AUC"],
            "Average Precision": (
                metrics["Average Precision"]
            ),
            "PR-AUC": metrics["PR-AUC"],
            "Accuracy": metrics["Accuracy"],
            "Balanced Accuracy": (
                metrics["Balanced Accuracy"]
            ),
            "Precision": metrics["Precision"],
            "Recall": metrics["Recall"],
            "F1-score": metrics["F1-score"],
            "Specificity": metrics["Specificity"],
            "Precision@5%": budget_5["Precision"],
            "Recall@5%": budget_5["Recall"],
            "Illicit Found@5%": int(
                budget_5["Illicit Found"]
            ),
            "False Alerts@5%": int(
                budget_5["Licit Reviewed"]
            ),
            "Lift@5%": budget_5["Lift"],
            "Training Time (s)": training_time
        }

        results.append(result)

        print(
            f"ROC-AUC: "
            f"{result['ROC-AUC']:.4f}"
        )

        print(
            f"Average Precision: "
            f"{result['Average Precision']:.4f}"
        )

        print(
            f"Recall@5%: "
            f"{result['Recall@5%']:.4f}"
        )

        print(
            f"Illicit Found@5%: "
            f"{result['Illicit Found@5%']}"
        )

        print(
            f"Training time: "
            f"{training_time:.2f}s"
        )

        # Save partial results after every model
        pd.DataFrame(results).to_csv(
            REPORT_DIR / "rf_tuning_progress.csv",
            index=False
        )

    return pd.DataFrame(results)

def select_best_random_forest(results):

    # Best overall ranking performance
    ranked = results.sort_values(
        by=[
            "Average Precision",
            "Recall@5%",
            "ROC-AUC"
        ],
        ascending=[False, False, False]
    ).reset_index(drop=True)

    best_ap = ranked.iloc[0]

    # Best fixed-budget performance
    budget_ranked = results.sort_values(
        by=[
            "Recall@5%",
            "Average Precision",
            "ROC-AUC"
        ],
        ascending=[False, False, False]
    ).reset_index(drop=True)

    best_budget = budget_ranked.iloc[0]

    print("\n=== Best Random Forest by AP ===")

    print(best_ap.to_string())

    print("\n=== Best Random Forest by Review Budget ===")

    print(best_budget.to_string())

    # Save all tuning results
    ranked.to_csv(
        REPORT_DIR / "rf_tuning_results.csv",
        index=False
    )

    budget_ranked.to_csv(
        REPORT_DIR / "rf_budget_ranked_results.csv",
        index=False
    )

    # Save the best parameter combinations
    best_ap.to_frame().T.to_csv(
        REPORT_DIR / "best_rf_ap_parameters.csv",
        index=False
    )

    best_budget.to_frame().T.to_csv(
        REPORT_DIR / "best_rf_budget_parameters.csv",
        index=False
    )

    return ranked, best_ap, best_budget

def compare_models(best_ap, best_budget):

    lr_file = (
        PROJECT_ROOT
        / "reports"
        / "optimization_refined"
        / "lr_tuning_results.csv"
    )

    # Use original LR results if refined results
    # are not available
    if not lr_file.exists():

        lr_file = (
            PROJECT_ROOT
            / "reports"
            / "optimization"
            / "lr_tuning_results.csv"
        )

    lr_results = pd.read_csv(
        lr_file,
        keep_default_na=False
    )

    # Original baseline
    baseline = lr_results.loc[
        (lr_results["C"] == 1.0)
        & (lr_results["Class Weight"] == "None")
    ].iloc[0]

    # Best LR by AP
    best_lr_ap = lr_results.sort_values(
        [
            "Average Precision",
            "Recall@5%",
            "ROC-AUC"
        ],
        ascending=False
    ).iloc[0]

    # Best LR by review budget
    best_lr_budget = lr_results.sort_values(
        [
            "Recall@5%",
            "Average Precision",
            "ROC-AUC"
        ],
        ascending=False
    ).iloc[0]

    selected_models = [
        ("Baseline LR", baseline),
        ("Optimized LR - AP", best_lr_ap),
        ("Optimized LR - Budget", best_lr_budget),
        ("Random Forest - AP", best_ap),
        ("Random Forest - Budget", best_budget)
    ]

    metrics = [
        "ROC-AUC",
        "Average Precision",
        "PR-AUC",
        "Accuracy",
        "Balanced Accuracy",
        "Precision",
        "Recall",
        "F1-score",
        "Specificity",
        "Precision@5%",
        "Recall@5%",
        "Illicit Found@5%",
        "False Alerts@5%",
        "Lift@5%"
    ]

    comparison_rows = []

    for model_name, result in selected_models:

        row = {"Model": model_name}

        for metric in metrics:

            row[metric] = float(result[metric])

        comparison_rows.append(row)

    comparison = pd.DataFrame(comparison_rows)

    print("\n=== Validation Model Comparison ===")

    print(
        comparison.set_index("Model")
        .T.round(4)
        .to_string()
    )

    comparison.to_csv(
        REPORT_DIR / "validation_model_comparison.csv",
        index=False
    )

    return comparison

def plot_model_comparison(comparison):

    plot_settings = [
        (
            "ROC-AUC",
            "Validation ROC-AUC Comparison",
            "model_auc_comparison.png"
        ),
        (
            "Average Precision",
            "Validation Average Precision Comparison",
            "model_ap_comparison.png"
        ),
        (
            "F1-score",
            "Validation F1-score Comparison",
            "model_f1_comparison.png"
        ),
        (
            "Illicit Found@5%",
            "Illicit Transactions Found at 5% Budget",
            "model_budget_comparison.png"
        )
    ]

    for metric, title, filename in plot_settings:

        fig, ax = plt.subplots(figsize=(10, 6))

        bars = ax.barh(
            comparison["Model"],
            comparison[metric]
        )

        ax.invert_yaxis()

        ax.set_xlabel(metric)

        ax.set_title(title)

        ax.grid(axis="x", alpha=0.3)

        if metric == "Illicit Found@5%":

            ax.set_xlim(0, 350)

            ax.bar_label(
                bars,
                fmt="%.0f",
                padding=3
            )

        else:

            ax.set_xlim(0, 1.08)

            ax.bar_label(
                bars,
                fmt="%.4f",
                padding=3
            )

        fig.tight_layout()

        fig.savefig(
            REPORT_DIR / filename,
            dpi=300
        )

        plt.close(fig)


def main():

    # 1. Load data
    data = load_data()

    # 2. Preserve the original time-based split
    train, holdout, feature_columns = (
        prepare_time_split(data)
    )

    # 3. Development training and validation
    early_train = train.loc[
        train["time_step"].between(1, 24)
    ].copy()

    validation = train.loc[
        train["time_step"].between(25, 34)
    ].copy()

    X_train = early_train[feature_columns]

    y_train = (
        early_train["class"] == 1
    ).astype(int)

    X_validation = validation[feature_columns]

    y_validation = (
        validation["class"] == 1
    ).astype(int)

    print("\n=== Random Forest Data Split ===")

    print(
        f"Training rows: {len(early_train):,}"
    )

    print(
        f"Validation rows: {len(validation):,}"
    )

    print(
        f"Reserved holdout rows: {len(holdout):,}"
    )

    # 4. Reuse existing preprocessing
    preprocessor = build_preprocessor(
        early_train,
        validation,
        feature_columns
    )

    # 5. Hyperparameter tuning
    results = tune_random_forest(
        preprocessor,
        X_train,
        y_train,
        X_validation,
        y_validation,
        validation
    )

    # 6. Select best models
    ranked, best_ap, best_budget = (
        select_best_random_forest(results)
    )

    # 7. Display tuning results
    display_columns = [
        "N Estimators",
        "Max Depth",
        "Min Samples Leaf",
        "Class Weight",
        "ROC-AUC",
        "Average Precision",
        "Precision",
        "Recall",
        "F1-score",
        "Precision@5%",
        "Recall@5%",
        "Illicit Found@5%",
        "Training Time (s)"
    ]

    print("\n=== Random Forest Tuning Results ===")

    print(
        ranked[display_columns]
        .round(4)
        .to_string(index=False)
    )

    # 8. Compare with Logistic Regression
    comparison = compare_models(
        best_ap,
        best_budget
    )

    # 9. Generate comparison plots
    plot_model_comparison(comparison)

    print("\n=== Random Forest Optimization Completed ===")

    print(f"Results saved to: {REPORT_DIR}")


if __name__ == "__main__":
    main()