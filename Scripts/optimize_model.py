from pathlib import Path
from itertools import product
from time import perf_counter

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression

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

REPORT_DIR = PROJECT_ROOT / "reports" / "optimization"

REPORT_DIR.mkdir(parents=True, exist_ok=True)


C_VALUES = [
    0.001,
    0.01,
    0.1,
    1.0,
    10.0,
    100.0
]

CLASS_WEIGHTS = [
    None,
    "balanced"
]

def tune_logistic_regression(
    preprocessor,
    X_train,
    y_train,
    X_validation,
    y_validation,
    validation
):

    results = []

    combinations = list(
        product(C_VALUES, CLASS_WEIGHTS)
    )

    total_models = len(combinations)

    for i, (c, weight) in enumerate(
        combinations, start=1
    ):

        print(
            f"\nTraining model {i}/{total_models}: "
            f"C={c}, class_weight={weight}"
        )

        model = Pipeline(
            steps=[
                (
                    "preprocessor",
                    clone(preprocessor)
                ),
                (
                    "classifier",
                    LogisticRegression(
                        solver="lbfgs",
                        C=c,
                        class_weight=weight,
                        max_iter=2000
                    )
                )
            ]
        )

        # Train the candidate model
        start_time = perf_counter()

        model.fit(X_train, y_train)

        training_time = perf_counter() - start_time

        # Generate validation risk scores
        y_scores = model.predict_proba(
            X_validation
        )[:, 1]

        # Calculate standard performance metrics
        metrics, _ = evaluate_performance(
            y_validation,
            y_scores,
            threshold=0.5
        )

        # Evaluate the 5% review budget
        budget_results = evaluate_review_budget(
            validation,
            y_validation,
            y_scores,
            budgets=(0.05,)
        )

        budget_5 = budget_results.iloc[0]

        iterations = int(
            model.named_steps["classifier"]
            .n_iter_.max()
        )

        result = {
            "C": c,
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
            "Illicit Found@5%": (
                int(budget_5["Illicit Found"])
            ),
            "False Alerts@5%": (
                int(budget_5["Licit Reviewed"])
            ),
            "Lift@5%": budget_5["Lift"],
            "Iterations": iterations,
            "Training Time (s)": training_time
        }

        results.append(result)

        print(
            f"ROC-AUC: {result['ROC-AUC']:.4f}"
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
            f"Training time: {training_time:.2f}s"
        )

    return pd.DataFrame(results)

def compare_with_baseline(results):

    # Identify the original baseline model
    baseline = results.loc[
        (results["C"] == 1.0)
        & (results["Class Weight"] == "None")
    ].iloc[0]

    # Select the model based on validation AP
    ranked = results.sort_values(
        by=[
            "Average Precision",
            "Recall@5%",
            "ROC-AUC"
        ],
        ascending=[False, False, False]
    ).reset_index(drop=True)

    best = ranked.iloc[0]

    print("\n=== Best Logistic Regression Parameters ===")

    print(f"C: {best['C']}")

    print(
        f"Class Weight: {best['Class Weight']}"
    )

    comparison_metrics = [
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

    comparison = pd.DataFrame({
        "Metric": comparison_metrics,
        "Baseline LR": [
            baseline[m] for m in comparison_metrics
        ],
        "Optimized LR": [
            best[m] for m in comparison_metrics
        ]
    })

    comparison["Difference"] = (
        comparison["Optimized LR"]
        - comparison["Baseline LR"]
    )

    print("\n=== Baseline vs Optimized LR ===")

    print(
        comparison.round(4).to_string(index=False)
    )

    comparison.to_csv(
        REPORT_DIR / "lr_model_comparison.csv",
        index=False
    )

    ranked.to_csv(
        REPORT_DIR / "lr_tuning_results.csv",
        index=False
    )

    best.to_frame().T.to_csv(
        REPORT_DIR / "best_lr_parameters.csv",
        index=False
    )

    # Also identify the best model for the 5% review budget
    best_budget = results.sort_values(
        ["Recall@5%", "Average Precision"],
        ascending=False
    ).iloc[0]

    print("\n=== Best Model for 5% Review Budget ===")

    print(
        best_budget[
            [
                "C",
                "Class Weight",
                "Average Precision",
                "Recall@5%",
                "Precision@5%",
                "Illicit Found@5%"
            ]
        ].to_string()
    )

    return ranked, comparison

def plot_tuning_results(results):

    metrics_to_plot = [
        (
            "Average Precision",
            "Average Precision vs Regularization",
            "lr_ap_tuning.png"
        ),
        (
            "ROC-AUC",
            "ROC-AUC vs Regularization",
            "lr_auc_tuning.png"
        ),
        (
            "Recall@5%",
            "Recall at 5% Review Budget",
            "lr_review_recall_tuning.png"
        ),
        (
            "F1-score",
            "F1-score vs Regularization",
            "lr_f1_tuning.png"
        )
    ]

    for metric, title, filename in metrics_to_plot:

        plt.figure(figsize=(9, 6))

        for weight in ["None", "balanced"]:

            subset = results.loc[
                results["Class Weight"] == weight
            ].sort_values("C")

            plt.plot(
                subset["C"],
                subset[metric],
                marker="o",
                label=f"Class Weight: {weight}"
            )

        plt.xscale("log")

        plt.xlabel("Regularization Parameter C")

        plt.ylabel(metric)

        plt.title(title)

        plt.xticks(
            C_VALUES,
            [str(c) for c in C_VALUES]
        )

        plt.legend()

        plt.grid(alpha=0.3)

        plt.tight_layout()

        plt.savefig(
            REPORT_DIR / filename,
            dpi=300
        )

        plt.close()

def main():

    # 1. Load the modeling dataset
    data = load_data()

    # 2. Preserve the original time-based split
    train, holdout, feature_columns = (
        prepare_time_split(data)
    )

    # 3. Create training and validation datasets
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

    print("\n=== Optimization Data Split ===")

    print(
        f"Training rows: {len(early_train):,}"
    )

    print(
        f"Validation rows: {len(validation):,}"
    )

    print(
        f"Reserved holdout rows: {len(holdout):,}"
    )

    # 4. Build the existing preprocessor
    preprocessor = build_preprocessor(
        early_train,
        validation,
        feature_columns
    )

    # 5. Perform hyperparameter tuning
    results = tune_logistic_regression(
        preprocessor,
        X_train,
        y_train,
        X_validation,
        y_validation,
        validation
    )

    # 6. Compare candidate models
    ranked, comparison = compare_with_baseline(
        results
    )

    print("\n=== Logistic Regression Tuning Results ===")

    display_columns = [
        "C",
        "Class Weight",
        "ROC-AUC",
        "Average Precision",
        "Precision",
        "Recall",
        "F1-score",
        "Precision@5%",
        "Recall@5%",
        "Illicit Found@5%",
        "Iterations",
        "Training Time (s)"
    ]

    print(
        ranked[display_columns]
        .round(4)
        .to_string(index=False)
    )

    # 7. Generate optimization plots
    plot_tuning_results(results)

    print("\n=== Optimization Completed Successfully ===")

    print(f"Results saved to: {REPORT_DIR}")


if __name__ == "__main__":
    main()