# Ranking Suspicious Bitcoin Transactions

**Review Budget Simulation and Time Analysis**

[Open the live Streamlit dashboard](https://renrania-31011-finalproject-appdashboard-3ng7qo.streamlit.app/)

[Open the presentation video](https://drive.google.com/file/d/15DW6MWfFo3Y1eFn8mCpVZgAE33cIYEVy/view?usp=drive_link)


## Project Overview

Compliance teams on cryptocurrency platforms have limited capacity to review Bitcoin transactions. This project uses the Elliptic++ dataset to score transactions for illicit risk and rank them within each time step. We simulate how many known illicit transactions analysts could find by reviewing the highest ranked cases under different budgets.

The project uses Google Cloud Storage (GCS) for raw files, MySQL for data quality checks and exploratory data analysis (EDA), Python and scikit-learn for modeling, and Streamlit to present the results.

## Business Objective

> When analysts can review only a limited number of transactions per time step, how should they prioritize cases to find more illicit activity?

- Rank transactions by estimated illicit risk.
- Compare risk based review with random review at the same budget.
- Examine how transaction labels and feature patterns change over time.
- Provide an interactive dashboard for exploring the review results.

### Evaluation Metrics

| Metric | What it measures |
|---|---|
| Average precision (AP) | How well the model concentrates illicit transactions near the top of the ranking across score thresholds. |
| ROC-AUC | How often a randomly selected illicit transaction scores above a randomly selected licit transaction. |
| Precision at the review budget | The share of reviewed transactions labeled illicit. |
| Capture rate at the review budget | The share of known illicit transactions found within the budget. |

## Data Sources

**Dataset:** [Elliptic++ Transactions Dataset](https://github.com/git-disl/EllipticPlusPlus), released by Youssef Elmougy and Ling Liu in 2023. See the [dataset paper](https://doi.org/10.1145/3580305.3599803).

The data covers **203,769 Bitcoin transactions**, **234,355 directed edges**, and **49 time steps**.

| File | Contents | Local location |
|---|---|---|
| `txs_features.csv` | Transaction ID, time step, and 182 model features: 93 local, 72 aggregate, and 17 augmented features. | `data/raw/txs_features.csv` |
| `txs_classes.csv` | One label per transaction: illicit, licit, or unknown. | `data/raw/txs_classes.csv` |
| `txs_edgelist.csv` | Source and target transaction IDs for directed transaction links. | `data/raw/txs_edgelist.csv` |

### Obtaining the Data

Download the three transaction CSVs from the [official Elliptic++ repository](https://github.com/git-disl/EllipticPlusPlus) and place them in `data/raw/`. The raw files are excluded from version control because of their size. The feature file alone is approximately 663 MB.

## Architecture

```mermaid
flowchart LR
    A["Local Elliptic++ CSVs"] -->|ingest.py| B["Google Cloud Storage"]
    B -->|import.py| C["MySQL"]
    C --> D["SQL quality checks and EDA"]
    A --> E["Python training and evaluation"]
    E --> F["Streamlit dashboard"]
```

| Stage | Implementation |
|---|---|
| Cloud ingestion | `ingest.py` validates and profiles the local CSVs, then uploads them to GCS. A SHA-256 checksum lets it skip unchanged files on repeat runs. |
| Database loading | `import.py` reads the CSVs from GCS and loads them into MySQL. `Data_Structure.sql` defines the three tables. |
| Data quality and EDA | MySQL queries check key integrity, missing values, label coverage, and changes across time steps. |
| Model training | Python reads the local feature and label CSVs, joins them by transaction ID, and fits a baseline logistic regression model with scikit-learn. |
| Visualization | The Streamlit dashboard presents the transaction risk ranking and review budget analysis. |

### MySQL Schema

- `txs_features` contains one row per transaction, keyed by `tx_id`.
- `txs_classes` links one label to each transaction by transaction ID.
- `txs_edges` stores a directed link as a pair of transaction IDs. Both IDs refer to transactions in `txs_features`.

## Data Findings and Model Evaluation

- **Label coverage.** Of the 203,769 transactions, 46,564 have known labels, including 4,545 illicit transactions. The other 157,205 transactions have unknown labels.
- **Missing features.** The same 965 transactions are missing all 17 augmented features in the source CSV. The baseline fills missing augmented values using medians learned from the training data.
- **Time split.** The baseline is trained on known labels from time steps **1–34**. Final model conclusions use the holdout set from time steps **35–49**. The illicit share among known labels fell from **11.58%** in the earlier period to **6.50%** in the later period.
- **Preprocessing.** The training pipeline applies `log1p` to selected augmented features and standardizes the model inputs. It learns imputation and scaling parameters from the training set.
- **Review simulation.** Within each holdout time step, transactions with known labels are sorted by risk score. The simulation compares the top-ranked transactions with random review under the same budget and on the same holdout population. Unknown labels are excluded from supervised training and evaluation.

## Repository Structure

| Path | Purpose |
|---|---|
| `Scripts/` | Data ingestion, database loading, SQL analysis, and model training scripts. |
| `Docs/` | Ingestion instructions, EER diagram, EDA documentation, and presentation slides. |
| `app/` | Streamlit dashboard code. |
| `data/raw/` | Local input CSVs downloaded from Elliptic++. |
| `.github/workflows/` | GitHub Actions workflow configuration. |
| `requirements.txt` | Python dependencies. |

## Setup

### 1. Clone the repository and install dependencies

```bash
git clone https://github.com/renrania/31011_FinalProject.git
cd 31011_FinalProject
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

In Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` to activate the environment.

### 2. Download the raw files

Follow [Obtaining the Data](#obtaining-the-data) and place the three CSVs in `data/raw/`.

### 3. Configure GCS and MySQL

Follow the guides below to configure Google Cloud authentication,
GCS bucket access, Cloud SQL connectivity, and the required
environment variables:

- [Automated Data Ingestion Guide](Docs/ingest.md)
- [GCS to Cloud SQL Import Guide](Docs/import.md)

Ensure that the Cloud SQL instance is running and the Cloud SQL
Auth Proxy is listening on `127.0.0.1:3307` before running the
database import script.

Keep database passwords, Google Cloud credentials, and local
configuration files outside version control.

### 4. Upload the CSVs and load MySQL

The project implements an automated data pipeline that transfers
the raw Elliptic++ CSV files from local storage to Google Cloud
Storage and subsequently to Cloud SQL for MySQL.

#### Step 1: Upload raw data to GCS

From the project root, run:

```bash
python Scripts/ingest.py
```

The ingestion script validates and profiles the raw CSV files,
uploads them to GCS, and skips unchanged files using SHA-256
checksum verification.

#### Step 2: Initialize the MySQL database

Execute `Scripts/Data_Structure.sql` in MySQL Workbench to create
the `elliptic_project` database and its three destination tables.

This initialization step is required for a new database.

#### Step 3: Import data from GCS into MySQL

With the Cloud SQL Auth Proxy running and the required environment
variables configured, execute:

```bash
python Scripts/import.py
```

Enter the MySQL password when prompted.

The import script downloads the CSV files directly from GCS,
validates the database schemas, converts data types, preserves
missing values as SQL NULL, and inserts records in batches.

All three datasets are imported within a single transaction,
which is committed after successful row count verification.

The script also prevents duplicate imports by rejecting execution
when the destination tables already contain data.

#### Step 4: Validate the imported data

The automated import pipeline successfully loaded the following
datasets into Cloud SQL:

| Destination Table | Columns | Rows |
|---|---:|---:|
| `txs_features` | 184 | 203,769 |
| `txs_classes` | 2 | 203,769 |
| `txs_edges` | 2 | 234,355 |
| **Total** | | **641,893** |

Post-import validation checks include row counts, transaction ID
uniqueness, referential integrity, class distribution, missing
values, and time step coverage.

Duplicate import protection was also successfully tested.

Run the project's SQL quality checks and EDA queries against
the populated tables before proceeding to downstream analytics.

For detailed setup instructions, validation queries, and
troubleshooting, refer to the
[GCS to Cloud SQL Import Guide](Docs/import.md).

### 5. Run the baseline model

```bash
python Scripts/train_model.py
```

The baseline reads the local CSVs. You can open the [live dashboard](https://renrania-31011-finalproject-appdashboard-3ng7qo.streamlit.app/) directly to explore the published results.

## Roadmap

### Week 1: Data Preparation and Ingestion

- Set up the repository and initial README.
- Download and profile the source data.
- Build the automated ingestion pipeline and upload files to GCS.
- Create the MySQL schema and EER diagram.
- Test repeated ingestion.

### Week 2: SQL Analysis and Modeling Data

- Write SQL queries for data quality and EDA.
- Document key findings and prepare the modeling dataset.

### Week 3: Modeling and Dashboard

- Train a logistic regression baseline and generate risk rankings.
- Build and publish the Streamlit dashboard.
- Extend automated testing.

### Week 4: Testing and Final Delivery

- Verify reproducibility and test the complete pipeline.
- Finalize business findings, presentation, recorded briefing, and submission package.

## Team Members

| Team member | Responsibilities |
|---|---|
| Xitong Xiang | Automated ingestion and database import, refined the model, and assessed model performance. |
| Yuhe Wu | Wrote the EDA report and built the interactive dashboard. |
| Qianran Ren | Designed the EER diagram, wrote SQL for data quality checks and EDA, and trained the baseline model. |
