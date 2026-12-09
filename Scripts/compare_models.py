from pathlib import Path
from time import perf_counter

import joblib
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier

from sklearn.metrics import (
    roc_curve,
    roc_auc_score,
    precision_recall_curve,
    average_precision_score,
    ConfusionMatrixDisplay,
)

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

REPORT_DIR = PROJECT_ROOT / "reports" / "final"

MODEL_DIR = PROJECT_ROOT / "models"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

MODEL_DIR.mkdir(parents=True, exist_ok=True)

FINAL_MODEL_NAME = "Random Forest"

REVIEW_BUDGETS = (
    0.01, 0.02, 0.05,
    0.10, 0.15, 0.20
)

def build_candidate_models(preprocessor):

    classifiers = {

        "Baseline LR": LogisticRegression(
            solver="lbfgs",
            C=1.0,
            max_iter=2000,
        ),

        "Optimized LR - AP": LogisticRegression(
            solver="lbfgs",
            C=100.0,
            class_weight=None,
            max_iter=2000,
        ),

        "Optimized LR - Budget": LogisticRegression(
            solver="lbfgs",
            C=10.0,
            class_weight=None,
            max_iter=2000,
        ),

        "Random Forest": RandomForestClassifier(
            n_estimators=200,
            max_depth=None,
            min_samples_leaf=1,
            class_weight="balanced",
            max_features="sqrt",
            random_state=42,
            n_jobs=-1,
        ),
    }

    models = {}

    for name, classifier in classifiers.items():

        models[name] = Pipeline(
            steps=[
                (
                    "preprocessor",
                    clone(preprocessor)
                ),
                (
                    "classifier",
                    classifier
                ),
            ]
        )

    return models

def train_and_evaluate(
    models,
    train,
    holdout,
    feature_columns
):

    X_train = train[feature_columns]

    y_train = (
        train["class"] == 1
    ).astype(int)

    X_test = holdout[feature_columns]

    y_test = (
        holdout["class"] == 1
    ).astype(int)

    all_metrics = []

    all_budget_results = []

    all_scores = {}

    for name, model in models.items():

        print(f"\n=== Training {name} ===")

        start_time = perf_counter()

        # Fit using time steps 1-34 only
        model.fit(X_train, y_train)

        training_time = (
            perf_counter() - start_time
        )

        # Evaluate time steps 35-49
        y_scores = model.predict_proba(
            X_test
        )[:, 1]

        all_scores[name] = y_scores

        metrics, y_pred = evaluate_performance(
            y_test,
            y_scores,
            threshold=0.5
        )

        budget_results = evaluate_review_budget(
            holdout,
            y_test,
            y_scores,
            budgets=REVIEW_BUDGETS
        )

        budget_5 = budget_results.loc[
            np.isclose(
                budget_results["Review Budget"],
                0.05
            )
        ].iloc[0]

        metrics["Model"] = name

        metrics["Dataset"] = "Holdout (35-49)"

        metrics["Precision@5%"] = (
            budget_5["Precision"]
        )

        metrics["Recall@5%"] = (
            budget_5["Recall"]
        )

        metrics["Illicit Found@5%"] = int(
            budget_5["Illicit Found"]
        )

        metrics["False Alerts@5%"] = int(
            budget_5["Licit Reviewed"]
        )

        metrics["Lift@5%"] = budget_5["Lift"]

        metrics["Training Time (s)"] = (
            training_time
        )

        all_metrics.append(metrics)

        budget_results.insert(
            0, "Model", name
        )

        all_budget_results.append(
            budget_results
        )

        print(
            f"ROC-AUC: "
            f"{metrics['ROC-AUC']:.4f}"
        )

        print(
            f"Average Precision: "
            f"{metrics['Average Precision']:.4f}"
        )

        print(
            f"F1-score: "
            f"{metrics['F1-score']:.4f}"
        )

        print(
            f"Precision@5%: "
            f"{metrics['Precision@5%']:.2%}"
        )

        print(
            f"Recall@5%: "
            f"{metrics['Recall@5%']:.2%}"
        )

        print(
            f"Illicit Found@5%: "
            f"{metrics['Illicit Found@5%']}"
        )

        print(
            f"False Alerts@5%: "
            f"{metrics['False Alerts@5%']}"
        )

    metrics_df = pd.DataFrame(all_metrics)

    budgets_df = pd.concat(
        all_budget_results,
        ignore_index=True
    )

    return (
        metrics_df,
        budgets_df,
        all_scores,
        y_test
    )

def plot_final_results(
    metrics_df,
    budgets_df,
    all_scores,
    y_test
):

    # 1. ROC curve comparison
    plt.figure(figsize=(9, 7))

    for name, scores in all_scores.items():

        fpr, tpr, _ = roc_curve(
            y_test, scores
        )

        auc_value = roc_auc_score(
            y_test, scores
        )

        plt.plot(
            fpr,
            tpr,
            label=f"{name} (AUC={auc_value:.4f})"
        )

    plt.plot(
        [0, 1],
        [0, 1],
        "--",
        label="Random Classifier"
    )

    plt.xlabel("False Positive Rate")
    plt.ylabel("True Positive Rate")
    plt.title("Final Holdout ROC Curve Comparison")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "final_roc_comparison.png",
        dpi=300
    )

    plt.close()

    # 2. Precision-recall curve comparison
    plt.figure(figsize=(9, 7))

    for name, scores in all_scores.items():

        precision, recall, _ = (
            precision_recall_curve(
                y_test, scores
            )
        )

        ap = average_precision_score(
            y_test, scores
        )

        plt.plot(
            recall,
            precision,
            label=f"{name} (AP={ap:.4f})"
        )

    plt.axhline(
        y=y_test.mean(),
        linestyle="--",
        label="Random Ranking Reference"
    )

    plt.xlabel("Recall")
    plt.ylabel("Precision")
    plt.title("Final Holdout Precision-Recall Comparison")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "final_pr_comparison.png",
        dpi=300
    )

    plt.close()

    # 3. Review budget curves
    for metric in ["Recall", "Precision"]:

        plt.figure(figsize=(9, 7))

        for name in budgets_df["Model"].unique():

            subset = budgets_df.loc[
                budgets_df["Model"] == name
            ].sort_values("Review Budget")

            plt.plot(
                subset["Actual Review Rate"] * 100,
                subset[metric] * 100,
                marker="o",
                label=name
            )

        plt.xlabel("Actual Review Rate (%)")
        plt.ylabel(f"{metric} (%)")
        plt.title(f"Review Budget vs {metric}")
        plt.legend()
        plt.grid(alpha=0.3)
        plt.tight_layout()

        plt.savefig(
            REPORT_DIR
            / f"final_budget_{metric.lower()}.png",
            dpi=300
        )

        plt.close()

    # 4. Final model confusion matrix
    final_scores = all_scores[FINAL_MODEL_NAME]

    final_predictions = (
        final_scores >= 0.5
    ).astype(int)

    fig, ax = plt.subplots(figsize=(7, 6))

    ConfusionMatrixDisplay.from_predictions(
        y_test,
        final_predictions,
        labels=[0, 1],
        display_labels=["Licit", "Illicit"],
        cmap="Blues",
        ax=ax
    )

    ax.set_title(
        "Final Random Forest Confusion Matrix"
    )

    fig.tight_layout()

    fig.savefig(
        REPORT_DIR / "final_confusion_matrix.png",
        dpi=300
    )

    plt.close(fig)

    # 5. Summary metric comparison
    for metric in [
        "ROC-AUC",
        "Average Precision",
        "F1-score",
        "Illicit Found@5%",
        "False Alerts@5%"
    ]:

        fig, ax = plt.subplots(figsize=(10, 6))

        bars = ax.barh(
            metrics_df["Model"],
            metrics_df[metric]
        )

        ax.invert_yaxis()
        ax.set_title(f"Final Holdout: {metric}")
        ax.set_xlabel(metric)
        ax.grid(axis="x", alpha=0.3)

        if metric.endswith("@5%"):

            ax.bar_label(
                bars, fmt="%.0f", padding=3
            )

            ax.set_xlim(
                0,
                max(1, metrics_df[metric].max()) * 1.2
            )

        else:

            ax.bar_label(
                bars, fmt="%.4f", padding=3
            )

            ax.set_xlim(0, 1.1)

        filename = (
            metric.lower()
            .replace(" ", "_")
            .replace("@", "_at_")
            .replace("%", "pct")
        )

        fig.tight_layout()

        fig.savefig(
            REPORT_DIR / f"comparison_{filename}.png",
            dpi=300
        )

        plt.close(fig)

def save_final_outputs(
    models,
    holdout,
    all_scores,
    feature_columns
):

    # Save the pre-selected final model
    final_model = models[FINAL_MODEL_NAME]

    model_path = (
        MODEL_DIR / "final_random_forest.joblib"
    )

    joblib.dump(
        final_model,
        model_path,
        compress=3
    )

    # Save required feature names
    pd.DataFrame({
        "feature": feature_columns
    }).to_csv(
        MODEL_DIR / "model_features.csv",
        index=False
    )

    # Create holdout predictions
    predictions = holdout[
        ["tx_id", "time_step", "class"]
    ].copy()

    predictions["actual_illicit"] = (
        predictions["class"] == 1
    ).astype(int)

    predictions["illicit_score"] = (
        all_scores[FINAL_MODEL_NAME]
    )

    predictions["predicted_illicit"] = (
        predictions["illicit_score"] >= 0.5
    ).astype(int)

    # Rank within each time step
    predictions = predictions.sort_values(
        ["time_step", "illicit_score", "tx_id"],
        ascending=[True, False, True]
    ).reset_index(drop=True)

    predictions["rank_within_step"] = (
        predictions.groupby("time_step")
        .cumcount() + 1
    )

    predictions["review_budget_5pct"] = np.ceil(
        0.05 * predictions.groupby("time_step")[
            "tx_id"
        ].transform("size")
    ).astype(int)

    predictions["selected_for_review"] = (
        predictions["rank_within_step"]
        <= predictions["review_budget_5pct"]
    ).astype(int)

    predictions.to_csv(
        REPORT_DIR / "final_holdout_predictions.csv",
        index=False
    )

    # Verify saved model can be loaded
    loaded_model = joblib.load(model_path)

    reloaded_scores = loaded_model.predict_proba(
        holdout[feature_columns]
    )[:, 1]

    np.testing.assert_allclose(
        reloaded_scores,
        all_scores[FINAL_MODEL_NAME]
    )

    print("\n=== Final Model Saved ===")

    print(f"Model path: {model_path}")

    print("Model reload verification passed.")

def main():

    # 1. Load modeling data
    data = load_data()

    train, holdout, feature_columns = (
        prepare_time_split(data)
    )

    print("\n=== Final Evaluation Data Split ===")

    print(
        f"Final training rows: {len(train):,}"
    )

    print(
        f"Holdout rows: {len(holdout):,}"
    )

    print(
        "Holdout illicit transactions: "
        f"{(holdout['class'] == 1).sum():,}"
    )

    print(
        "Holdout illicit prevalence: "
        f"{(holdout['class'] == 1).mean():.2%}"
    )

    # 2. Build preprocessing
    preprocessor = build_preprocessor(
        train,
        holdout,
        feature_columns
    )

    # 3. Define fixed candidate models
    models = build_candidate_models(
        preprocessor
    )

    # 4. Train and evaluate
    (
        metrics_df,
        budgets_df,
        all_scores,
        y_test
    ) = train_and_evaluate(
        models,
        train,
        holdout,
        feature_columns
    )

    # 5. Display final comparison
    display_columns = [
        "Model",
        "ROC-AUC",
        "Average Precision",
        "Accuracy",
        "Balanced Accuracy",
        "Precision",
        "Recall",
        "F1-score",
        "Precision@5%",
        "Recall@5%",
        "Illicit Found@5%",
        "False Alerts@5%",
        "Lift@5%"
    ]

    print("\n=== Final Holdout Model Comparison ===")

    print(
        metrics_df[display_columns]
        .set_index("Model")
        .T.round(4)
        .to_string()
    )

    # 6. Save performance results
    metrics_df.to_csv(
        REPORT_DIR / "final_model_metrics.csv",
        index=False
    )

    budgets_df.to_csv(
        REPORT_DIR / "final_review_budget_metrics.csv",
        index=False
    )

    # 7. Display selected model budget results
    final_budget = budgets_df.loc[
        budgets_df["Model"] == FINAL_MODEL_NAME
    ]

    print("\n=== Final Random Forest Review Budget ===")

    print(
        final_budget.round(4)
        .to_string(index=False)
    )

    # 8. Generate plots
    plot_final_results(
        metrics_df,
        budgets_df,
        all_scores,
        y_test
    )

    # 9. Save final model and predictions
    save_final_outputs(
        models,
        holdout,
        all_scores,
        feature_columns
    )

    print("\n=== Final Evaluation Completed ===")

    print(
        f"Pre-selected final model: {FINAL_MODEL_NAME}"
    )

    print(f"Reports saved to: {REPORT_DIR}")

    print(f"Model saved to: {MODEL_DIR}")


if __name__ == "__main__":
    main()