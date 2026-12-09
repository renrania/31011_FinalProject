from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression

from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    accuracy_score,
    balanced_accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report,
    roc_curve,
    precision_recall_curve,
    ConfusionMatrixDisplay,
    auc,
)

from train_model import (
    load_data,
    prepare_time_split,
    build_preprocessor,
)


# Output directory
PROJECT_ROOT = Path(__file__).resolve().parents[1]

REPORT_DIR = PROJECT_ROOT / "reports" / "baseline"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

def build_baseline_model(preprocessor):

    model = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            (
                "classifier",
                LogisticRegression(
                    solver="lbfgs",
                    C=1.0,
                    max_iter=2000,
                ),
            ),
        ]
    )

    return model

def evaluate_performance(
    y_true,
    y_scores,
    threshold=0.5
):

    # Convert probability scores into binary predictions
    y_pred = (y_scores >= threshold).astype(int)

    # Confusion matrix
    tn, fp, fn, tp = confusion_matrix(
        y_true,
        y_pred,
        labels=[0, 1]
    ).ravel()

    # Precision-recall curve
    precision, recall, _ = precision_recall_curve(
        y_true,
        y_scores
    )

    metrics = {
        "Threshold": threshold,
        "ROC-AUC": roc_auc_score(y_true, y_scores),
        "Average Precision": average_precision_score(
            y_true, y_scores
        ),
        "PR-AUC": auc(recall, precision),
        "Accuracy": accuracy_score(y_true, y_pred),
        "Balanced Accuracy": balanced_accuracy_score(
            y_true, y_pred
        ),
        "Precision": precision_score(
            y_true, y_pred, zero_division=0
        ),
        "Recall": recall_score(
            y_true, y_pred, zero_division=0
        ),
        "F1-score": f1_score(
            y_true, y_pred, zero_division=0
        ),
        "Specificity": tn / (tn + fp),
        "True Positives": tp,
        "False Positives": fp,
        "True Negatives": tn,
        "False Negatives": fn,
    }

    return metrics, y_pred

def evaluate_review_budget(
    evaluation_data,
    y_true,
    y_scores,
    budgets=(0.01, 0.02, 0.05, 0.10, 0.15, 0.20)
):

    ranked = evaluation_data[
        ["tx_id", "time_step"]
    ].copy()

    ranked["actual_illicit"] = np.asarray(y_true)
    ranked["illicit_score"] = np.asarray(y_scores)

    # Rank transactions within each time step
    ranked = ranked.sort_values(
        ["time_step", "illicit_score", "tx_id"],
        ascending=[True, False, True]
    ).reset_index(drop=True)

    ranked["rank_within_step"] = (
        ranked.groupby("time_step").cumcount() + 1
    )

    ranked["step_size"] = (
        ranked.groupby("time_step")["tx_id"]
        .transform("size")
    )

    total_transactions = len(ranked)
    total_illicit = ranked["actual_illicit"].sum()

    prevalence = total_illicit / total_transactions

    results = []

    for budget in budgets:

        review_limit = np.ceil(
            budget * ranked["step_size"]
        ).astype(int)

        reviewed = ranked.loc[
            ranked["rank_within_step"] <= review_limit
        ]

        reviewed_count = len(reviewed)

        illicit_found = int(
            reviewed["actual_illicit"].sum()
        )

        licit_reviewed = reviewed_count - illicit_found

        precision_at_budget = (
            illicit_found / reviewed_count
        )

        recall_at_budget = (
            illicit_found / total_illicit
        )

        lift = precision_at_budget / prevalence

        results.append({
            "Review Budget": budget,
            "Actual Review Rate": (
                reviewed_count / total_transactions
            ),
            "Transactions Reviewed": reviewed_count,
            "Illicit Found": illicit_found,
            "Licit Reviewed": licit_reviewed,
            "Illicit Missed": total_illicit - illicit_found,
            "Precision": precision_at_budget,
            "Recall": recall_at_budget,
            "Lift": lift,
        })

    return pd.DataFrame(results)

def plot_evaluation(
    y_true,
    y_scores,
    y_pred,
    budget_results
):

    # 1. ROC Curve
    fpr, tpr, _ = roc_curve(y_true, y_scores)

    roc_auc = roc_auc_score(y_true, y_scores)

    plt.figure(figsize=(8, 6))

    plt.plot(
        fpr,
        tpr,
        label=f"Baseline LR (AUC = {roc_auc:.4f})"
    )

    plt.plot(
        [0, 1],
        [0, 1],
        linestyle="--",
        label="Random Classifier"
    )

    plt.xlabel("False Positive Rate")
    plt.ylabel("True Positive Rate")
    plt.title("Baseline Logistic Regression - ROC Curve")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "roc_curve.png",
        dpi=300
    )

    plt.close()

    # 2. Precision-Recall Curve
    precision, recall, _ = precision_recall_curve(
        y_true, y_scores
    )

    ap = average_precision_score(y_true, y_scores)

    plt.figure(figsize=(8, 6))

    plt.plot(
        recall,
        precision,
        label=f"Baseline LR (AP = {ap:.4f})"
    )

    plt.axhline(
        y=np.mean(y_true),
        linestyle="--",
        label="Random Ranking Reference"
    )

    plt.xlabel("Recall")
    plt.ylabel("Precision")
    plt.title("Baseline Logistic Regression - PR Curve")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "pr_curve.png",
        dpi=300
    )

    plt.close()

    # 3. Confusion Matrix
    fig, ax = plt.subplots(figsize=(7, 6))

    ConfusionMatrixDisplay.from_predictions(
        y_true,
        y_pred,
        labels=[0, 1],
        display_labels=["Licit", "Illicit"],
        cmap="Blues",
        ax=ax
    )

    ax.set_title("Baseline Model - Confusion Matrix")

    fig.tight_layout()

    fig.savefig(
        REPORT_DIR / "confusion_matrix.png",
        dpi=300
    )

    plt.close(fig)

    # 4. Review Budget vs Recall
    plt.figure(figsize=(8, 6))

    plt.plot(
        budget_results["Actual Review Rate"] * 100,
        budget_results["Recall"] * 100,
        marker="o",
        label="Baseline Logistic Regression"
    )

    plt.plot(
        [0, 100],
        [0, 100],
        linestyle="--",
        label="Random Review Reference"
    )

    plt.xlim(0, 22)
    plt.ylim(0, 100)

    plt.xlabel("Actual Review Rate (%)")
    plt.ylabel("Illicit Transactions Detected (%)")
    plt.title("Review Budget vs Illicit Detection Rate")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "review_budget_curve.png",
        dpi=300
    )

    plt.close()

    # 5. Review Budget vs Precision
    plt.figure(figsize=(8, 6))

    plt.plot(
        budget_results["Actual Review Rate"] * 100,
        budget_results["Precision"] * 100,
        marker="o"
    )

    plt.axhline(
        y=np.mean(y_true) * 100,
        linestyle="--",
        label="Overall Illicit Prevalence"
    )

    plt.xlabel("Actual Review Rate (%)")
    plt.ylabel("Precision Among Reviewed (%)")
    plt.title("Review Budget vs Review Precision")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / "review_precision_curve.png",
        dpi=300
    )

    plt.close()

def main():

    # 1. Load data using the existing pipeline
    data = load_data()

    # 2. Preserve the original time-based split
    train, holdout, feature_columns = (
        prepare_time_split(data)
    )

    # 3. Create development training and validation sets
    early_train = train.loc[
        train["time_step"].between(1, 24)
    ].copy()

    validation = train.loc[
        train["time_step"].between(25, 34)
    ].copy()

    X_train = early_train[feature_columns]
    y_train = (early_train["class"] == 1).astype(int)

    X_validation = validation[feature_columns]
    y_validation = (
        validation["class"] == 1
    ).astype(int)

    print("\n=== Evaluation Data Split ===")

    print(f"Training rows: {len(early_train):,}")
    print(f"Validation rows: {len(validation):,}")
    print(f"Reserved holdout rows: {len(holdout):,}")

    # 4. Build preprocessing and baseline model
    preprocessor = build_preprocessor(
        early_train,
        validation,
        feature_columns
    )

    model = build_baseline_model(preprocessor)

    # 5. Train baseline model
    print("\nTraining baseline model...")

    model.fit(X_train, y_train)

    # 6. Generate validation risk scores
    y_scores = model.predict_proba(
        X_validation
    )[:, 1]

    # 7. Calculate classification and ranking metrics
    metrics, y_pred = evaluate_performance(
        y_validation,
        y_scores,
        threshold=0.5
    )

    metrics_df = pd.DataFrame([metrics])

    metrics_df.insert(
        0,
        "Model",
        "Baseline Logistic Regression"
    )

    metrics_df.insert(
        1,
        "Dataset",
        "Validation (25-34)"
    )

    print("\n=== Baseline Model Performance ===")

    print(
        metrics_df.T.to_string(header=False)
    )

    print("\n=== Classification Report ===")

    print(
        classification_report(
            y_validation,
            y_pred,
            labels=[0, 1],
            target_names=["Licit", "Illicit"],
            zero_division=0
        )
    )

    # 8. Review budget simulation
    budget_results = evaluate_review_budget(
        validation,
        y_validation,
        y_scores
    )

    print("\n=== Review Budget Simulation ===")

    print(
        budget_results.round(4).to_string(
            index=False
        )
    )

    # 9. Save performance metrics
    metrics_df.to_csv(
        REPORT_DIR / "baseline_metrics.csv",
        index=False
    )

    budget_results.to_csv(
        REPORT_DIR / "review_budget_metrics.csv",
        index=False
    )

    # 10. Save validation predictions
    predictions = validation[
        ["tx_id", "time_step"]
    ].copy()

    predictions["actual_illicit"] = (
        y_validation.to_numpy()
    )

    predictions["illicit_score"] = y_scores
    predictions["predicted_illicit"] = y_pred

    predictions.to_csv(
        REPORT_DIR / "validation_predictions.csv",
        index=False
    )

    # 11. Generate plots
    plot_evaluation(
        y_validation,
        y_scores,
        y_pred,
        budget_results
    )

    print("\n=== Evaluation Completed Successfully ===")

    print(f"Results saved to: {REPORT_DIR}")

if __name__ == "__main__":
    main()