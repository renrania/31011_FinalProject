
# Automated Data Ingestion Guide

## 1. Overview

The automated data ingestion pipeline (`Scripts/ingest.py`) validates, profiles, and uploads the raw Elliptic++ datasets to Google Cloud Storage (GCS).

The pipeline provides the following functionalities:

- CSV file existence and structure validation.
- Header and column count validation.
- Row counting and reporting.
- Missing-value profiling.
- Environment-based cloud configuration.
- Automated data upload to Google Cloud Storage.
- SHA256 checksum comparison for file-level idempotency.
- Execution logging and error handling.

The pipeline preserves the original datasets without modifying, deleting, or imputing missing values.

## 2. Prerequisites

Before running the ingestion pipeline, ensure that:

- Python is installed.
- Required Python packages are installed.
- The three Elliptic++ CSV files are available locally.
- Google Cloud CLI is installed.
- An authorized Google Cloud account and project are available.
- Appropriate IAM permissions for the target GCS bucket have been granted.

## 3. Repository Setup and Dependency Installation

Clone the project repository:

```bash
git clone https://github.com/renrania/31011_FinalProject.git
cd 31011_FinalProject
```

If the repository has already been cloned, update the local main branch:

```bash
git switch main
git pull --ff-only origin main
```

Ensure that local changes have been committed or safely backed up before switching branches.

Install the required Python dependencies:

```bash
python -m pip install -r requirements.txt
```

The ingestion pipeline requires the `google-cloud-storage` Python package.

## 4. Data Preparation

The project uses three CSV files from the Elliptic++ dataset.

**Original data source:** https://github.com/git-disl/EllipticPlusPlus

| File | Description | Expected Rows | Columns |
|---|---|---:|---:|
| `txs_features.csv` | Transaction IDs, time steps, and transaction features | 203,769 | 184 |
| `txs_classes.csv` | Transaction classification labels | 203,769 | 2 |
| `txs_edgelist.csv` | Directed transaction relationships | 234,355 | 2 |

Due to their large file sizes, the raw datasets are not included in the GitHub repository.

Create the local data directory from the project root:

```bash
mkdir -p data/raw
```

Download the three CSV files from the original data source and place them in the following directory:

```text
31011_FinalProject/
├── data/
│   └── raw/
│       ├── txs_features.csv
│       ├── txs_classes.csv
│       └── txs_edgelist.csv
├── Scripts/
│   └── ingest.py
├── Docs/
│   └── ingest.md
├── requirements.txt
├── .gitignore
└── README.md
```

Ensure that all filenames and directory names match the expected structure. The lowercase `data/raw/` path is required for compatibility with case-sensitive operating systems and container environments.

Raw datasets are excluded from version control through `.gitignore`.

## 5. Google Cloud Storage Configuration

### 5.1 Environment Variables

The ingestion pipeline uses environment variables instead of hardcoded Google Cloud configuration.

The current project configuration is:

| Configuration | Value |
|---|---|
| GCP Project ID | `project-fa66e877-7eeb-4b19-aab` |
| GCS Bucket | `aml-final-project-raw-2026` |
| Storage Class | Standard |
| Location | US Multi-region |
| Object Prefix | `raw/` |
| Public Access | Prevented |

Set the following environment variables in the terminal:

```bash
export GCP_PROJECT_ID="project-fa66e877-7eeb-4b19-aab"
export GCS_BUCKET="aml-final-project-raw-2026"
```

Verify the configuration:

```bash
echo $GCP_PROJECT_ID
echo $GCS_BUCKET
```

These variables must be available in the terminal session used to execute the ingestion script.

If a new terminal session is opened, the variables may need to be configured again.

Users reproducing the pipeline in their own authorized Google Cloud environment can substitute their own project ID and bucket name without modifying the Python source code.

The uploaded datasets are stored under:

```text
gs://aml-final-project-raw-2026/raw/
├── txs_features.csv
├── txs_classes.csv
└── txs_edgelist.csv
```

### 5.2 IAM Permissions

Team members must be granted appropriate Google Cloud IAM permissions before accessing the shared bucket.

The ingestion script requires permissions to:

- Retrieve bucket metadata.
- Check whether objects already exist.
- Read existing object metadata.
- Upload new objects.
- Replace existing objects when source files have changed.

The recommended bucket-level IAM role for object operations is Storage Object User (`roles/storage.objectUser`).

Because the script uses `client.get_bucket()`, users also require the `storage.buckets.get` permission.

The bucket administrator must ensure that this permission is available through an appropriate IAM role.

Public access is not required. Team members should access the bucket through their authorized Google Cloud identities.

### 5.3 Google Cloud Authentication

Install the Google Cloud CLI if it is not already installed:

https://cloud.google.com/sdk/docs/install

Authenticate the Google Cloud CLI:

```bash
gcloud auth login
```

Set the active project:

```bash
gcloud config set project "$GCP_PROJECT_ID"
```

Configure Application Default Credentials (ADC):

```bash
gcloud auth application-default login
```

Sign in using the Google account that has been granted access to the target GCS bucket.

Update the ADC quota project:

```bash
gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"
```

This operation requires the `serviceusage.services.use` permission on the quota project.

The Google Cloud CLI and Application Default Credentials are separate authentication mechanisms. Changing the active CLI project does not automatically update the ADC quota project.

Verify CLI connectivity:

```bash
gcloud storage ls "gs://$GCS_BUCKET/"
```

Verify Python SDK connectivity:

```bash
python -c "import os; from google.cloud import storage; client = storage.Client(project=os.environ['GCP_PROJECT_ID']); bucket = client.get_bucket(os.environ['GCS_BUCKET']); print('Successfully connected to:', bucket.name)"
```

**Security Notice:** Do not commit Google Cloud credentials, access tokens, service account keys, passwords, or other sensitive authentication files to GitHub.

## 6. Running the Ingestion Pipeline

After installing the dependencies, preparing the datasets, configuring Google Cloud authentication, and setting the environment variables, navigate to the project root and execute:

```bash
python Scripts/ingest.py
```

The ingestion pipeline performs the following operations:

1. Reads the Google Cloud project ID and bucket name from environment variables.
2. Connects to the target GCS bucket.
3. Validates the structure of all three CSV files.
4. Profiles the datasets and reports missing values.
5. Calculates the SHA256 checksum of each local file.
6. Compares the local checksum with the metadata of the corresponding GCS object.
7. Uploads new or modified files and skips unchanged files.
8. Reports the execution status through logging.

All three CSV files are validated and profiled before the upload stage begins.

After execution, verify the uploaded files:

```bash
gcloud storage ls -l "gs://$GCS_BUCKET/raw/"
```

## 7. Expected Output

### 7.1 Initial Execution

When the datasets do not already exist in the GCS bucket, a successful execution should include the following messages:

```text
INFO - Starting AML data ingestion
INFO - txs_features.csv: 203769 rows, 184 columns validated
INFO - txs_classes.csv: 203769 rows, 2 columns validated
INFO - txs_edgelist.csv: 234355 rows, 2 columns validated

INFO - UPLOADED: gs://aml-final-project-raw-2026/raw/txs_features.csv
INFO - UPLOADED: gs://aml-final-project-raw-2026/raw/txs_classes.csv
INFO - UPLOADED: gs://aml-final-project-raw-2026/raw/txs_edgelist.csv

INFO - Ingestion completed successfully
```

Additional data profiling messages will also be displayed.

### 7.2 Repeated Execution

Run the ingestion script again:

```bash
python Scripts/ingest.py
```

When the datasets already exist in GCS and their contents remain unchanged, the pipeline should produce the following messages:

```text
INFO - SKIPPED (unchanged): raw/txs_features.csv
INFO - SKIPPED (unchanged): raw/txs_classes.csv
INFO - SKIPPED (unchanged): raw/txs_edgelist.csv

INFO - Ingestion completed successfully
```

This confirms that unchanged files are not uploaded repeatedly.

## 8. Data Quality Findings

During ingestion testing, the following data quality observations were identified:

| Dataset | Data Quality Findings |
|---|---|
| `txs_features.csv` | 17 augmented feature columns contain 965 missing values each, representing approximately 0.47% of the records per column. |
| `txs_classes.csv` | No empty fields detected. |
| `txs_edgelist.csv` | No empty fields detected. |

The missing-value profiling function identifies empty or whitespace-only fields. Textual missing-value indicators such as `NaN` and `NULL` are not automatically classified as missing values.

Missing values are reported but not modified during ingestion to preserve the integrity of the raw data layer.

Further data cleaning and transformation are handled during downstream processing.

## 9. Idempotency and Reproducibility

The ingestion pipeline implements file-level idempotency through SHA256 checksum comparison.

For each CSV file:

- If the corresponding GCS object does not exist, the file is uploaded.
- If the local checksum matches the checksum stored in the GCS object metadata, the upload is skipped.
- If the checksums differ or the remote checksum is missing, the file is uploaded to replace the existing object.

Repeated execution with unchanged source files and matching checksum metadata does not result in redundant uploads.

Database-level duplicate prevention is handled separately during relational database ingestion.

To reproduce the ingestion pipeline, users must have:

- Access to the original Elliptic++ datasets.
- The required Python dependencies.
- An authorized Google Cloud project and GCS bucket.
- Appropriate IAM permissions.
- Valid Application Default Credentials.
- The required `GCP_PROJECT_ID` and `GCS_BUCKET` environment variables.

No changes to the Python source code are required when switching between authorized Google Cloud environments.

## 10. Troubleshooting

| Error | Possible Cause | Recommended Solution |
|---|---|---|
| `ModuleNotFoundError` | Required Python package is missing | Run `python -m pip install -r requirements.txt`. |
| `FileNotFoundError` | CSV files are missing or stored in the wrong directory | Verify the lowercase `data/raw/` directory and filenames. |
| `KeyError: 'GCS_BUCKET'` | Bucket environment variable is missing | Export `GCS_BUCKET` before running the script. |
| `KeyError: 'GCP_PROJECT_ID'` | Project environment variable is missing | Export `GCP_PROJECT_ID` before running the script. |
| `DefaultCredentialsError` | Google Cloud authentication is not configured | Run `gcloud auth application-default login`. |
| ADC quota project mismatch | CLI project and ADC quota project differ | Run `gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"`. |
| `403 Forbidden` | Insufficient IAM permissions or project/account restrictions | Verify the target bucket, ADC identity, IAM permissions, and billing/account status. |
| `404 Not Found` | Incorrect or nonexistent bucket name | Verify the `GCS_BUCKET` environment variable. |
| CSV validation error | Invalid CSV structure or inconsistent column counts | Verify the integrity of the original dataset. |

## 11. Testing Status

The ingestion pipeline has successfully completed initial upload and repeated execution testing in the earlier environment.

All three datasets were successfully uploaded to the current GCS bucket on December 11, 2026 (local time).

- [x] CSV structure validation
- [x] Row and column count reporting
- [x] Missing-value profiling
- [x] Google Cloud Storage connectivity
- [x] Initial upload of all three datasets
- [x] SHA256 checksum comparison
- [x] File-level idempotency testing in the earlier environment
- [x] Environment-based cloud configuration
- [x] Successful migration to the current GCS bucket
- [ ] Confirm repeated execution against the current bucket
- [ ] Independent reproduction by another team member

---

[Back to Project README](../README.md)
