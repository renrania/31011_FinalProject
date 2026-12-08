from pathlib import Path

import pandas as pd
import numpy as np

from train_model import (
    load_data,
    prepare_time_split,
)


def main():

    data = load_data()

    train, holdout, feature_columns = (
        prepare_time_split(data)
    )

    early_train = train.loc[
        train["time_step"].between(1, 24)
    ].copy()

    validation = train.loc[
        train["time_step"].between(25, 34)
    ].copy()

    print("\n=== Data Leakage Check ===")

    # 1. Check excluded columns
    forbidden_columns = {
        "tx_id", "time_step", "class"
    }

    included_forbidden = (
        forbidden_columns.intersection(feature_columns)
    )

    print(
        "Forbidden predictors included:",
        included_forbidden
    )

    assert not included_forbidden

    # 2. Check transaction ID overlap
    train_ids = set(early_train["tx_id"])
    validation_ids = set(validation["tx_id"])

    overlap = train_ids.intersection(validation_ids)

    print(
        "Overlapping transaction IDs:",
        len(overlap)
    )

    assert len(overlap) == 0

    # 3. Check chronological order
    print(
        "Maximum training time step:",
        early_train["time_step"].max()
    )

    print(
        "Minimum validation time step:",
        validation["time_step"].min()
    )

    assert (
        early_train["time_step"].max()
        < validation["time_step"].min()
    )

    # 4. Check identical feature vectors
    train_hash = pd.util.hash_pandas_object(
        early_train[feature_columns],
        index=False
    )

    validation_hash = pd.util.hash_pandas_object(
        validation[feature_columns],
        index=False
    )

    duplicate_mask = validation_hash.isin(
        train_hash
    )

    print(
        "Validation rows with matching feature hashes:",
        int(duplicate_mask.sum())
    )

    # 5. Check feature-label correlation
    X_train = early_train[feature_columns]

    y_train = (
        early_train["class"] == 1
    ).astype(int)

    correlations = (
        X_train.corrwith(y_train)
        .abs()
        .sort_values(ascending=False)
    )

    print("\n=== Top 15 Feature-Label Correlations ===")

    print(
        correlations.head(15).to_string()
    )

    suspicious = correlations[
        correlations >= 0.95
    ]

    print("\n=== Features Requiring Further Inspection ===")

    if suspicious.empty:

        print(
            "No absolute Pearson correlations >= 0.95."
        )

    else:

        print(suspicious.to_string())

    print("\n=== Basic Leakage Checks Completed ===")

    print(
        "Feature provenance and temporal availability "
        "still require manual verification."
    )


if __name__ == "__main__":
    main()