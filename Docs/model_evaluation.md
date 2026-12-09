# Model Evaluation and Optimization

## 1. Objective

The objective of this modeling task is to improve the identification and prioritization of suspicious Bitcoin transactions under limited investigator review capacity. Model performance is evaluated using both statistical classification metrics and operational review-budget metrics.

## 2. Dataset and Temporal Split

The Elliptic++ dataset contains 203,769 transactions, including 4,545 illicit transactions, 42,019 licit transactions, and 157,205 transactions with unknown labels.

Only transactions with known labels were used for supervised model training and evaluation. The models utilized 182 numerical predictors, excluding transaction identifiers, time steps, and class labels.

| Dataset | Time Steps | Transactions |
|---|---|---:|
| Development Training | 1–24 | 23,606 |
| Validation | 25–34 | 6,288 |
| Final Training | 1–34 | 29,894 |
| Final Holdout | 35–49 | 16,670 |

A chronological split was adopted to simulate prediction on future transactions and prevent future observations from entering model training.

## 3. Data Preprocessing

The preprocessing pipeline included:

- Standardization of 165 anonymous transaction features.
- Median imputation, logarithmic transformation, and standardization of 16 augmented features.
- Median imputation and standardization of transaction fees without logarithmic transformation.

All preprocessing parameters were fitted exclusively on the corresponding training dataset.

## 4. Baseline Model Evaluation

The baseline model was a logistic regression classifier with L2 regularization and C = 1.0.

On the validation dataset, the baseline achieved a ROC-AUC of 0.9220, average precision of 0.7088, and F1-score of 0.6814.

Under a 5% review budget, the baseline identified 268 illicit transactions out of 320 reviewed transactions, achieving a review precision of 83.75%.

## 5. Model Optimization

### 5.1 Logistic Regression

Twelve hyperparameter combinations were evaluated by varying the regularization parameter C and class weights.

The model with C = 100 and no class weighting achieved the highest validation average precision of 0.7792 and ROC-AUC of 0.9575.

The model with C = 10 and no class weighting achieved the best validation performance among logistic regression models under the 5% review budget, identifying 275 illicit transactions.

### 5.2 Random Forest

Eighteen Random Forest hyperparameter combinations were evaluated by varying maximum tree depth, minimum samples per leaf, and class weights.

The selected Random Forest configuration was:

- Number of estimators: 200
- Maximum depth: None
- Minimum samples per leaf: 1
- Class weight: balanced
- Maximum features: sqrt
- Random state: 42

The model was selected based on validation ranking performance and its ability to identify illicit transactions under a fixed review budget.

## 6. Final Holdout Evaluation

After hyperparameter selection, all four candidate models were retrained using time steps 1–34 and evaluated on the independent holdout period covering time steps 35–49.

| Metric | Baseline LR | Optimized LR (AP) | Optimized LR (Budget) | Random Forest |
|---|---:|---:|---:|---:|
| ROC-AUC | 0.8956 | 0.9005 | 0.8987 | 0.9297 |
| Average Precision | 0.5448 | 0.3252 | 0.3356 | 0.7931 |
| Accuracy | 0.9212 | 0.9269 | 0.9245 | 0.9792 |
| F1-score | 0.4960 | 0.5546 | 0.5349 | 0.8113 |
| Precision@5% | 0.4518 | 0.1962 | 0.2687 | 0.5470 |
| Recall@5% | 0.3509 | 0.1524 | 0.2087 | 0.4247 |
| Illicit Found@5% | 380 | 165 | 226 | 460 |
| False Alerts@5% | 461 | 676 | 615 | 381 |

Random Forest achieved the strongest overall ranking performance and the highest detection rate under the fixed review budget.

## 7. Business Impact

Under a 5% per-time-step review budget, both the baseline and final Random Forest model reviewed 841 transactions.

Compared with the baseline, Random Forest:

- Increased illicit transaction detection from 380 to 460, representing a 21.05% improvement.
- Reduced false alerts from 461 to 381, representing a 17.35% reduction.
- Increased review precision from 45.18% to 54.70%.
- Achieved a lift of approximately 8.42 relative to the overall holdout illicit prevalence.

These improvements were achieved without increasing investigator review workload in the labeled-data simulation.

## 8. Review Budget Simulation

| Review Budget | Transactions Reviewed | Illicit Found | Precision | Recall |
|---|---:|---:|---:|---:|
| 1% | 174 | 107 | 61.49% | 9.88% |
| 2% | 341 | 206 | 60.41% | 19.02% |
| 5% | 841 | 460 | 54.70% | 42.47% |
| 10% | 1,676 | 751 | 44.81% | 69.34% |
| 15% | 2,508 | 847 | 33.77% | 78.21% |
| 20% | 3,343 | 883 | 26.41% | 81.53% |

The results demonstrate diminishing marginal detection benefits as review capacity increases beyond 10%.

## 9. Data Leakage and Generalization

Basic leakage diagnostics confirmed that:

- Transaction identifiers, time steps, and class labels were excluded from model predictors.
- Development training and validation datasets contained no overlapping transaction identifiers.
- The chronological ordering of the datasets was preserved.
- No matching feature-vector hashes were detected across the development training and validation datasets.
- No individual feature exhibited an absolute Pearson correlation of 0.95 or greater with the target.

However, these diagnostics do not conclusively eliminate all potential leakage. The temporal availability of precomputed aggregate features requires further verification.

The illicit transaction prevalence decreased from 19.77% in the validation period to 6.50% in the holdout period. The resulting performance differences highlight the importance of chronological evaluation and monitoring temporal distribution shifts.

## 10. Final Model and Reproducibility

The final Random Forest pipeline was serialized using joblib. Successful model reloading and prediction consistency were verified.

To reproduce the modeling workflow, run the following commands from the project root:

```bash
python -m pip install -r requirements.txt
python Scripts/train_model.py
python Scripts/evaluate_model.py
python Scripts/optimize_model.py
python Scripts/optimize_random_forest.py
python Scripts/check_model_leakage.py
python Scripts/compare_models.py
```

Key output artifacts include:

- `models/final_random_forest.joblib`
- `models/model_features.csv`
- `reports/final/final_model_metrics.csv`
- `reports/final/final_review_budget_metrics.csv`
- `reports/final/final_holdout_predictions.csv`

## 11. Limitations and Future Improvements

The review-budget simulation includes only transactions with known labels and therefore does not fully represent a production alert queue containing unknown transactions.

The model's predicted scores have not been calibrated as reliable probabilities of illicit activity. The availability of aggregate features at prediction time also requires further verification.

Future improvements may include probability calibration, dynamic review-budget allocation, temporal drift monitoring, feature provenance verification, and integration with the cloud-based data pipeline and Streamlit dashboard.

## 12. Conclusion

Random Forest was selected as the final model because it demonstrated superior ranking performance and operational effectiveness on the independent holdout dataset. The model improved illicit transaction detection while reducing false alerts under the same simulated investigator review capacity.