from pathlib import Path

import pandas as pd
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.base import clone
from sklearn.metrics import average_precision_score, roc_auc_score


# 1. Locate the raw data
PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

FEATURES_FILE = RAW_DIR / "txs_features.csv"
CLASSES_FILE = RAW_DIR / "txs_classes.csv"


# 2. Load and validate the CSV files
def load_data() -> pd.DataFrame:
    for path in (FEATURES_FILE, CLASSES_FILE):
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

    print("Loading txs_features.csv. This may take a moment...")
    features = pd.read_csv(FEATURES_FILE, low_memory=False)
    classes = pd.read_csv(CLASSES_FILE)

    # 2a. Standardize column names in memory
    features.columns = (
        features.columns.str.strip()
        .str.lower()
        .str.replace(r"\s+", "_", regex=True)
    )
    classes.columns = (
        classes.columns.str.strip()
        .str.lower()
        .str.replace(r"\s+", "_", regex=True)
    )

    # The CSV may use txId, which becomes txid after lowercasing.
    features = features.rename(columns={"txid": "tx_id"})
    classes = classes.rename(columns={"txid": "tx_id"})

    required_features = {"tx_id", "time_step"}
    required_classes = {"tx_id", "class"}

    if not required_features.issubset(features.columns):
        raise ValueError(
            f"Missing feature columns: "
            f"{required_features - set(features.columns)}. "
            f"First five columns found: {features.columns[:5].tolist()}"
        )

    if not required_classes.issubset(classes.columns):
        raise ValueError(
            f"Missing class columns: "
            f"{required_classes - set(classes.columns)}. "
            f"Columns found: {classes.columns.tolist()}"
        )

    if features["tx_id"].isna().any() or classes["tx_id"].isna().any():
        raise ValueError("Transaction IDs contain missing values.")

    if features["tx_id"].duplicated().any():
        raise ValueError("Duplicate transaction IDs in txs_features.csv.")

    if classes["tx_id"].duplicated().any():
        raise ValueError("Duplicate transaction IDs in txs_classes.csv.")

    # Match each transaction to its original class label.
    label_lookup = classes.set_index("tx_id")["class"]
    matched_labels = features["tx_id"].map(label_lookup).rename("class")
    features = pd.concat([features, matched_labels], axis=1)

    if features["class"].isna().any():
        missing_n = features["class"].isna().sum()
        raise ValueError(
            f"{missing_n:,} transactions have no matching class label."
        )

    return features

# 3. Select model features and split labeled data by time
def prepare_time_split(
    data: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    if not pd.api.types.is_numeric_dtype(data["time_step"]):
        raise ValueError("time_step must contain numeric values.")

    if data["time_step"].isna().any() or not data["time_step"].between(1, 49).all():
        raise ValueError("time_step contains missing or out-of-range values.")

    feature_columns = [
        column
        for column in data.columns
        if column not in {"tx_id", "time_step", "class"}
    ]

    if len(feature_columns) != 182:
        raise ValueError(
            f"Expected 182 model features, found {len(feature_columns)}."
        )

    non_numeric = [
        column
        for column in feature_columns
        if not pd.api.types.is_numeric_dtype(data[column])
    ]
    if non_numeric:
        raise ValueError(f"Non-numeric model features: {non_numeric[:10]}")

    known_labels = data["class"].isin([1, 2])
    train_mask = known_labels & data["time_step"].between(1, 34)
    holdout_mask = known_labels & data["time_step"].between(35, 49)

    train = data.loc[train_mask].copy()
    holdout = data.loc[holdout_mask].copy()

    if len(train) + len(holdout) != int(known_labels.sum()):
        raise ValueError("Some labeled transactions were not assigned to a split.")

    print("\n=== Time-Based Split ===")
    print("Training period: time steps 1–34")
    print(f"Training transactions: {len(train):,}")
    print(f"Training illicit: {(train['class'] == 1).sum():,}")
    print(f"Training licit: {(train['class'] == 2).sum():,}")
    print("Holdout period: time steps 35–49")
    print(f"Holdout transactions: {len(holdout):,}")
    print(f"Unknown transactions excluded from training: {(data['class'] == 3).sum():,}")
    print(f"Model feature columns: {len(feature_columns)}")

    return train, holdout, feature_columns

# 4. Build preprocessing for the baseline model
def build_preprocessor(
    train: pd.DataFrame,
    holdout: pd.DataFrame,
    feature_columns: list[str],
) -> ColumnTransformer:
    anonymous_columns = [
        column
        for column in feature_columns
        if column.startswith(("local_feature_", "aggregate_feature_"))
    ]
    augmented_columns = [
        column
        for column in feature_columns
        if column not in anonymous_columns
    ]

    if len(anonymous_columns) != 165 or len(augmented_columns) != 17:
        raise ValueError(
            "Expected 165 anonymous features and 17 augmented features; "
            f"found {len(anonymous_columns)} and {len(augmented_columns)}."
        )

    if "fees" not in augmented_columns:
        raise ValueError("Expected augmented feature 'fees' was not found.")

    # Keep fees on its original scale; log1p has little effect on tiny BTC fees.
    log_columns = [
        column for column in augmented_columns if column != "fees"
    ]

    for name, subset in (("training", train), ("holdout", holdout)):
        if subset[anonymous_columns].isna().any().any():
            raise ValueError(f"Anonymous features have missing values in {name} data.")
        if subset[log_columns].lt(0).any().any():
            raise ValueError(f"Log-transformed features have negative values in {name} data.")

    log_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("log", FunctionTransformer(np.log1p)),
            ("scaler", StandardScaler()),
        ]
    )

    fees_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )

    preprocessor = ColumnTransformer(
        transformers=[
            ("anonymous", StandardScaler(), anonymous_columns),
            ("log_augmented", log_pipeline, log_columns),
            ("fees", fees_pipeline, ["fees"]),
        ],
        remainder="drop",
    )

    print("\n=== Preprocessing Setup ===")
    print(f"Anonymous features standardized: {len(anonymous_columns)}")
    print(f"Augmented features imputed, log-transformed, and standardized: {len(log_columns)}")
    print("Fees imputed and standardized without log transformation")
    print(
        "Training transactions with missing augmented values: "
        f"{train[augmented_columns].isna().any(axis=1).sum():,}"
    )
    print(
        "Holdout transactions with missing augmented values: "
        f"{holdout[augmented_columns].isna().any(axis=1).sum():,}"
    )

    return preprocessor

# Print a readable data summary
def main() -> None:
    data = load_data()

    print("\n=== Modeling Data Check ===")
    print(f"Total transactions: {len(data):,}")
    print(f"Original feature columns: {len(data.columns) - 1}")
    print(f"Number of time steps: {data['time_step'].nunique()}")
    print(f"Illicit (class=1): {(data['class'] == 1).sum():,}")
    print(f"Licit (class=2): {(data['class'] == 2).sum():,}")
    print(f"Unknown (class=3): {(data['class'] == 3).sum():,}")
    print(f"Other labels: {(~data['class'].isin([1, 2, 3])).sum():,}")
    train, holdout, feature_columns = prepare_time_split(data)
    preprocessor = build_preprocessor(train, holdout, feature_columns)

    # 5. Train the baseline logistic regression model
    y_train = (train["class"] == 1).astype(int)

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

    print("\n=== Baseline Model Training ===")
    print("Model: Logistic Regression with L2 regularization")
    print(f"Training rows: {len(train):,}")
    print(f"Training features: {len(feature_columns)}")

    model.fit(train[feature_columns], y_train)

    # Confirm that the trained model can produce valid ranking scores.
    train_scores = model.predict_proba(train[feature_columns])[:, 1]

    if len(train_scores) != len(train):
        raise ValueError("The number of training scores does not match the training rows.")
    if not np.isfinite(train_scores).all():
        raise ValueError("Training scores contain NaN or infinite values.")
    if ((train_scores < 0) | (train_scores > 1)).any():
        raise ValueError("Training scores fall outside the range 0 to 1.")

    iterations = model.named_steps["classifier"].n_iter_[0]
    print(f"Optimization iterations: {iterations}")
    print(f"Valid training scores generated: {len(train_scores):,}")
    print("Step 4 complete: Baseline model trained; holdout performance not evaluated.")
        # 6. Preliminary validation within the training period
    early_train = train.loc[train["time_step"].between(1, 24)]
    validation = train.loc[train["time_step"].between(25, 34)]

    y_early = (early_train["class"] == 1).astype(int)
    y_validation = (validation["class"] == 1).astype(int)

    if y_validation.nunique() != 2:
        raise ValueError("Validation data must contain both licit and illicit transactions.")

    # Clone creates an unfitted copy, so validation data cannot enter training.
    validation_model = clone(model)
    validation_model.fit(early_train[feature_columns], y_early)

    illicit_index = list(
        validation_model.named_steps["classifier"].classes_
    ).index(1)
    validation_scores = validation_model.predict_proba(
        validation[feature_columns]
    )[:, illicit_index]

    # Rank transactions separately within each time step.
    ranked = validation[["tx_id", "time_step"]].copy()
    ranked["actual_illicit"] = y_validation.to_numpy()
    ranked["illicit_score"] = validation_scores
    ranked = ranked.sort_values(
        ["time_step", "illicit_score", "tx_id"],
        ascending=[True, False, True],
    ).reset_index(drop=True)

    ranked["rank_within_step"] = ranked.groupby("time_step").cumcount() + 1
    ranked["review_budget"] = np.ceil(
        0.05 * ranked.groupby("time_step")["tx_id"].transform("size")
    ).astype(int)

    reviewed = ranked.loc[
        ranked["rank_within_step"] <= ranked["review_budget"]
    ]
    illicit_found = int(reviewed["actual_illicit"].sum())
    total_illicit = int(y_validation.sum())

    print("\n=== Preliminary Validation: Time Steps 25–34 ===")
    print(f"Validation transactions: {len(validation):,}")
    print(f"Illicit transactions: {total_illicit:,}")
    print(f"Illicit prevalence: {y_validation.mean():.2%}")
    print(f"Average precision (AP): {average_precision_score(y_validation, validation_scores):.4f}")
    print(f"ROC-AUC: {roc_auc_score(y_validation, validation_scores):.4f}")
    print("Review policy: top 5% of known-label transactions per time step")
    print(f"Transactions reviewed: {len(reviewed):,}")
    print(f"Illicit transactions found: {illicit_found:,}")
    print(f"Precision among reviewed: {illicit_found / len(reviewed):.2%}")
    print(f"Share of illicit transactions found: {illicit_found / total_illicit:.2%}")


if __name__ == "__main__":
    main()