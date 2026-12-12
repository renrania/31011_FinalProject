# GCS to Cloud SQL Data Import

## 1. Overview

The `Scripts/import.py` script automates the transfer of the Elliptic++ transaction datasets from Google Cloud Storage (GCS) to Cloud SQL for MySQL.

This script connects the cloud-based raw data storage layer to the relational database layer, providing a reproducible and validated data import pipeline.

The script supports:

- Automated CSV downloads from GCS.
- SHA-256 checksum verification when checksum metadata is available.
- CSV header and database schema validation.
- Data type conversion and missing value handling.
- Batch insertion into MySQL.
- Transaction management and rollback.
- Row count verification.
- Duplicate import protection.
- Explicit data replacement through an optional command-line argument.

## 2. Data Pipeline

```text
Local CSV Files
       |
       | ingest.py
       v
Google Cloud Storage (Raw Data Layer)
       |
       | import.py
       v
Cloud SQL for MySQL (Relational Data Layer)
       |
       v
Data Quality Validation and SQL Analysis
```

The import script retrieves source files directly from GCS rather than relying on locally stored raw datasets.

## 3. Source and Destination

### Google Cloud Storage

- GCP Project ID: `project-fa66e877-7eeb-4b19-aab`
- Bucket: `aml-final-project-raw-2026`
- Source prefix: `raw/`

### Cloud SQL for MySQL

- Instance name: `aml-mysql`
- Region: `us-central1`
- Database: `elliptic_project`
- Connection method: Cloud SQL Auth Proxy
- Local proxy address: `127.0.0.1:3307`

### Dataset Mapping

| Source CSV File | Destination Table | Columns | Expected Rows |
|---|---|---:|---:|
| txs_features.csv | txs_features | 184 | 203,769 |
| txs_classes.csv | txs_classes | 2 | 203,769 |
| txs_edgelist.csv | txs_edges | 2 | 234,355 |
| **Total** | | | **641,893** |

## 4. Prerequisites

Before running the import script, ensure that:

- Python is installed.
- Google Cloud CLI is installed and configured.
- Cloud SQL Auth Proxy is installed.
- The user has appropriate GCS read permissions and Cloud SQL connection permissions.
- The three source CSV files have been uploaded to GCS.
- The Cloud SQL instance is running.
- The MySQL database and destination tables have been created.

Install the required Python dependencies:

```bash
python -m pip install -r requirements.txt
```

The main dependencies for this script are:

- `google-cloud-storage`
- `mysql-connector-python`

## 5. Google Cloud Authentication

Configure the active GCP project:

```bash
gcloud config set project project-fa66e877-7eeb-4b19-aab
```

Configure Application Default Credentials:

```bash
gcloud auth application-default login
```

Set the quota project:

```bash
gcloud auth application-default set-quota-project project-fa66e877-7eeb-4b19-aab
```

Application Default Credentials allow the Python script and Cloud SQL Auth Proxy to authenticate without embedding Google Cloud credentials in the source code.

## 6. Start Cloud SQL Auth Proxy

Open a terminal and execute:

```bash
~/cloud-sql-tools/cloud-sql-proxy \
  --port 3307 \
  project-fa66e877-7eeb-4b19-aab:us-central1:aml-mysql
```

The expected output includes:

```text
Listening on 127.0.0.1:3307
The proxy has started successfully and is ready for new connections!
```

Keep this terminal running throughout the import process.

The executable path may differ depending on the local installation.

## 7. Initialize the Database

Execute the following SQL script using MySQL Workbench or another MySQL client:

```text
Scripts/Data_Structure.sql
```

This script creates the `elliptic_project` database and the three destination tables.

Verify the database structure:

```sql
USE elliptic_project;
SHOW TABLES;
```

Expected tables:

```text
txs_classes
txs_edges
txs_features
```

All destination tables must use the InnoDB storage engine to support transactional imports.

The current DDL should be executed on a new database because the `txs_features` table creation statement does not include `IF NOT EXISTS`.

## 8. Configure Environment Variables

Open a separate terminal from the repository root and configure the following environment variables:

```bash
export GCP_PROJECT_ID="project-fa66e877-7eeb-4b19-aab"
export GCS_BUCKET="aml-final-project-raw-2026"

export MYSQL_HOST="127.0.0.1"
export MYSQL_PORT="3307"
export MYSQL_USER="root"
export MYSQL_DATABASE="elliptic_project"
```

| Variable | Description |
|---|---|
| GCP_PROJECT_ID | Google Cloud project identifier |
| GCS_BUCKET | Source GCS bucket |
| MYSQL_HOST | MySQL connection hostname |
| MYSQL_PORT | Cloud SQL Auth Proxy listening port |
| MYSQL_USER | MySQL database username |
| MYSQL_DATABASE | Destination database |
| MYSQL_PASSWORD | Optional MySQL password environment variable |

If `MYSQL_PASSWORD` is not provided, the script securely prompts the user to enter the database password using Python's `getpass()` function.

Database passwords and Google Cloud credentials must not be committed to GitHub.

## 9. Run the Import Script

From the repository root, execute:

```bash
python Scripts/import.py
```

Enter the MySQL password when prompted.

The script performs the following operations:

1. Connects to the GCS bucket.
2. Downloads the three CSV files into a temporary directory.
3. Verifies file checksums when SHA-256 metadata is available.
4. Establishes a connection to Cloud SQL for MySQL.
5. Validates destination table schemas and storage engines.
6. Checks whether the destination tables already contain data.
7. Converts CSV values into compatible MySQL data types.
8. Inserts records in batches of 500 rows.
9. Verifies the final row counts.
10. Commits the transaction after successful validation.
11. Closes the database connection and removes temporary files.

If an exception occurs before a successful commit, the script attempts to roll back the transaction.

## 10. Data Quality and Integrity

### Schema Validation

The script retrieves column definitions directly from the MySQL database and matches them against the CSV headers.

Column names are normalized to accommodate differences in capitalization, spaces, and underscores.

The script rejects missing columns, duplicate normalized column names, unexpected column counts, and inconsistent row lengths.

### Missing Value Handling

Empty values and recognized missing-value indicators are converted to Python `None` and subsequently stored as SQL `NULL`.

No statistical imputation is performed during the import process.

### Data Type Conversion

CSV values are converted according to the destination MySQL column types, including:

- Integer types.
- Floating-point types.
- Decimal types.

Invalid numeric values and negative values for unsigned integer columns are rejected.

Numeric precision is subject to the destination MySQL column definitions.

### Batch Insertion

Records are inserted in batches of 500 rows to reduce database communication overhead and control memory consumption.

### Transaction Management

All three datasets are imported within a single database transaction.

The transaction is committed only after the expected row counts have been verified. This reduces the risk of leaving partially imported datasets in the database.

## 11. Duplicate Import Protection and Data Replacement

By default, the script prevents duplicate imports.

If any destination table already contains records, running:

```bash
python Scripts/import.py
```

produces an expected error similar to:

```text
RuntimeError: Target tables already contain data.
Use --replace only if you intend to reload all three tables.
```

This behavior prevents accidental duplication or replacement of existing records.

To intentionally replace the existing datasets, execute:

```bash
python Scripts/import.py --replace
```

This option deletes existing records from the three destination tables and reloads the source datasets within a single transaction.

**Warning:** Only use `--replace` when a full replacement of the existing datasets is intended. Ensure that no other import process is running concurrently.

The script provides duplicate import protection and repeatable full reload functionality. It does not currently implement automatic checksum-based skipping of unchanged database contents.

## 12. Post-Import Validation

Execute the following SQL query to verify the imported row counts:

```sql
USE elliptic_project;

SELECT 'txs_features' AS table_name,
       COUNT(*) AS row_count
FROM txs_features

UNION ALL

SELECT 'txs_classes', COUNT(*)
FROM txs_classes

UNION ALL

SELECT 'txs_edges', COUNT(*)
FROM txs_edges;
```

Expected results:

| Table | Row Count |
|---|---:|
| txs_features | 203,769 |
| txs_classes | 203,769 |
| txs_edges | 234,355 |

Additional data quality checks include transaction ID uniqueness, referential integrity, class distribution, missing values, and time step coverage.

### Expected Class Distribution

| Class | Description | Transactions |
|---|---|---:|
| 1 | Illicit | 4,545 |
| 2 | Licit | 42,019 |
| 3 | Unknown | 157,205 |

### Expected Missing Values

Each of the 17 augmented transaction features contains 965 missing values, representing approximately 0.47% of the transaction records.

### Expected Time Step Coverage

- Minimum time step: 1
- Maximum time step: 49
- Number of distinct time steps: 49

## 13. Testing Results

The import pipeline was tested against the Cloud SQL for MySQL instance.

| Test | Status |
|---|---|
| GCS connectivity and file retrieval | Passed |
| Cloud SQL connectivity | Passed |
| CSV and database schema compatibility | Passed |
| Initial data import | Passed |
| Row count verification | Passed |
| Post-import data quality checks | Passed |
| Duplicate import protection | Passed |
| Explicit replacement mode | Not independently tested |
| Rollback after a partial insertion failure | Not independently tested |

The duplicate import test confirmed that rerunning the script without the `--replace` argument produces the expected error instead of inserting duplicate records.

## 14. Troubleshooting

| Issue | Possible Solution |
|---|---|
| GCS permission denied |