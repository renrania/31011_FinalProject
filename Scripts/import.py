
import os
import csv
import math
import logging
import argparse
import tempfile
import hashlib

from pathlib import Path
from decimal import Decimal
from getpass import getpass

import mysql.connector
from google.cloud import storage


# ==========================================
# 1. Configuration
# ==========================================

BATCH_SIZE = 500

DATASETS = [
    {
        "filename": "txs_features.csv",
        "table": "txs_features",
        "expected_rows": 203769,
        "expected_columns": 184,
    },
    {
        "filename": "txs_classes.csv",
        "table": "txs_classes",
        "expected_rows": 203769,
        "expected_columns": 2,
    },
    {
        "filename": "txs_edgelist.csv",
        "table": "txs_edges",
        "expected_rows": 234355,
        "expected_columns": 2,
    },
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)


# ==========================================
# 2. Google Cloud Storage Connection
# ==========================================

def connect_gcs():

    project_id = os.environ["GCP_PROJECT_ID"]
    bucket_name = os.environ["GCS_BUCKET"]

    client = storage.Client(project=project_id)
    bucket = client.get_bucket(bucket_name)

    logger.info("Connected to GCS bucket: %s", bucket.name)

    return bucket


# ==========================================
# 3. Download CSV Files from GCS
# ==========================================

def calculate_sha256(file_path):

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as f:
        for chunk in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            sha256.update(chunk)

    return sha256.hexdigest()


def download_csv(bucket, filename, temp_dir):

    object_name = f"raw/{filename}"
    blob = bucket.blob(object_name)

    blob.reload()

    generation = blob.generation

    file_path = Path(temp_dir) / filename

    logger.info(
        "Downloading: gs://%s/%s",
        bucket.name,
        object_name
    )

    blob.download_to_filename(
        str(file_path),
        if_generation_match=generation,
        timeout=300
    )

    expected_hash = (blob.metadata or {}).get("sha256")

    if expected_hash:
        actual_hash = calculate_sha256(file_path)

        if actual_hash != expected_hash:
            raise ValueError(
                f"SHA256 checksum mismatch: {filename}"
            )

        logger.info("SHA256 verified: %s", filename)

    else:
        logger.warning(
            "No SHA256 metadata found: %s",
            filename
        )

    logger.info(
        "Downloaded: %s (%.2f MB)",
        filename,
        file_path.stat().st_size / (1024 ** 2)
    )

    return file_path


# ==========================================
# 4. MySQL Connection
# ==========================================

def connect_mysql():

    password = os.environ.get("MYSQL_PASSWORD")

    if not password:
        password = getpass("Enter MySQL password: ")

    connection = mysql.connector.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "3307")),
        user=os.environ.get("MYSQL_USER", "root"),
        password=password,
        database=os.environ.get(
            "MYSQL_DATABASE", "elliptic_project"
        ),
        autocommit=False,
        connection_timeout=30
    )

    logger.info(
        "Connected to MySQL database: %s",
        connection.database
    )

    return connection


# ==========================================
# 5. Retrieve MySQL Table Schema
# ==========================================

def get_table_schema(cursor, table_name):

    query = """
        SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
        ORDER BY ORDINAL_POSITION
    """

    cursor.execute(query, (table_name,))

    schema = cursor.fetchall()

    if not schema:
        raise ValueError(
            f"Table does not exist: {table_name}"
        )

    return schema


def validate_storage_engine(cursor, table_name):

    cursor.execute(
        """
        SELECT ENGINE
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
        """,
        (table_name,)
    )

    result = cursor.fetchone()

    if not result or result[0] != "InnoDB":
        raise ValueError(
            f"{table_name} must use InnoDB"
        )


# ==========================================
# 6. CSV Header and Schema Validation
# ==========================================

def normalize_column(column_name):

    return "".join(
        character
        for character in column_name.strip().lower()
        if character.isalnum()
    )


def validate_schema(file_path, schema, expected_columns):

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        reader = csv.reader(f, strict=True)
        header = next(reader, None)

    if not header:
        raise ValueError(
            f"Missing CSV header: {file_path.name}"
        )

    if len(header) != expected_columns:
        raise ValueError(
            f"{file_path.name}: expected "
            f"{expected_columns} CSV columns, "
            f"found {len(header)}"
        )

    if len(schema) != expected_columns:
        raise ValueError(
            f"Unexpected MySQL column count "
            f"for {file_path.name}"
        )

    normalized_header = [
        normalize_column(column)
        for column in header
    ]

    if len(set(normalized_header)) != len(header):
        raise ValueError(
            f"Duplicate CSV column names: {file_path.name}"
        )

    normalized_schema = [
        normalize_column(column[0])
        for column in schema
    ]

    if len(set(normalized_schema)) != len(schema):
        raise ValueError("Ambiguous MySQL column names")

    csv_positions = {
        name: index
        for index, name in enumerate(normalized_header)
    }

    missing_columns = [
        column[0]
        for column in schema
        if normalize_column(column[0]) not in csv_positions
    ]

    if missing_columns:
        raise ValueError(
            f"Missing CSV columns in {file_path.name}: "
            f"{missing_columns}"
        )

    column_mapping = [
        csv_positions[normalize_column(column[0])]
        for column in schema
    ]

    logger.info(
        "Schema validated: %s (%s columns)",
        file_path.name,
        expected_columns
    )

    return column_mapping


# ==========================================
# 7. Data Type Conversion
# ==========================================

def convert_value(value, data_type, column_type):

    value = value.strip()

    if value == "" or value.lower() in {
        "nan", "null", "none"
    }:
        return None

    if data_type in {
        "tinyint", "smallint", "mediumint",
        "int", "bigint"
    }:

        number = Decimal(value)

        if not number.is_finite():
            raise ValueError(f"Invalid integer: {value}")

        if number != number.to_integral_value():
            raise ValueError(
                f"Non-integer value: {value}"
            )

        number = int(number)

        if "unsigned" in column_type.lower() and number < 0:
            raise ValueError(
                f"Negative unsigned integer: {value}"
            )

        return number

    if data_type in {"float", "double", "real"}:

        number = float(value)

        if not math.isfinite(number):
            raise ValueError(
                f"Invalid floating-point value: {value}"
            )

        return number

    if data_type in {"decimal", "numeric"}:

        number = Decimal(value)

        if not number.is_finite():
            raise ValueError(
                f"Invalid decimal value: {value}"
            )

        return number

    return value


# ==========================================
# 8. Batch Insert
# ==========================================

def insert_csv(
    cursor,
    file_path,
    table_name,
    schema,
    column_mapping,
    expected_rows
):

    column_names = [
        f"`{column[0]}`"
        for column in schema
    ]

    placeholders = ", ".join(
        ["%s"] * len(schema)
    )

    insert_query = (
        f"INSERT INTO `{table_name}` "
        f"({', '.join(column_names)}) "
        f"VALUES ({placeholders})"
    )

    batch = []
    inserted_rows = 0

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        reader = csv.reader(f, strict=True)
        header = next(reader)

        for line_number, row in enumerate(
            reader, start=2
        ):

            if len(row) != len(header):
                raise ValueError(
                    f"{file_path.name}, line {line_number}: "
                    "Inconsistent column count"
                )

            converted_row = []

            for index, column in enumerate(schema):

                csv_index = column_mapping[index]

                try:
                    value = convert_value(
                        row[csv_index],
                        column[1],
                        column[2]
                    )

                except Exception as exc:
                    raise ValueError(
                        f"{file_path.name}, "
                        f"line {line_number}, "
                        f"column {column[0]}: {exc}"
                    ) from exc

                converted_row.append(value)

            batch.append(tuple(converted_row))

            if len(batch) >= BATCH_SIZE:

                cursor.executemany(
                    insert_query,
                    batch
                )

                inserted_rows += len(batch)
                batch.clear()

                if inserted_rows % 10000 == 0:
                    logger.info(
                        "%s: %s rows inserted",
                        table_name,
                        inserted_rows
                    )

        if batch:

            cursor.executemany(
                insert_query,
                batch
            )

            inserted_rows += len(batch)

    if inserted_rows != expected_rows:
        raise ValueError(
            f"{table_name}: expected {expected_rows} rows, "
            f"inserted {inserted_rows}"
        )

    logger.info(
        "Completed insertion: %s (%s rows)",
        table_name,
        inserted_rows
    )


# ==========================================
# 9. Row Count Verification
# ==========================================

def get_row_count(cursor, table_name):

    cursor.execute(
        f"SELECT COUNT(*) FROM `{table_name}`"
    )

    return cursor.fetchone()[0]


def verify_row_count(cursor, table_name, expected_rows):

    actual_rows = get_row_count(cursor, table_name)

    if actual_rows != expected_rows:
        raise ValueError(
            f"Row count mismatch for {table_name}: "
            f"expected {expected_rows}, "
            f"found {actual_rows}"
        )

    logger.info(
        "VERIFIED: %s = %s rows",
        table_name,
        actual_rows
    )


# ==========================================
# 10. Main Import Pipeline
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="Import AML datasets from GCS to MySQL"
    )

    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace existing data in the three AML tables"
    )

    args = parser.parse_args()

    logger.info("Starting GCS to MySQL import")

    connection = None
    cursor = None

    try:

        bucket = connect_gcs()

        with tempfile.TemporaryDirectory(
            prefix="aml_import_"
        ) as temp_dir:

            prepared_datasets = []

            # Download all source files
            for dataset in DATASETS:

                file_path = download_csv(
                    bucket,
                    dataset["filename"],
                    temp_dir
                )

                prepared_datasets.append({
                    **dataset,
                    "file_path": file_path
                })

            connection = connect_mysql()
            cursor = connection.cursor()

            # Validate all table schemas
            for dataset in prepared_datasets:

                validate_storage_engine(
                    cursor,
                    dataset["table"]
                )

                schema = get_table_schema(
                    cursor,
                    dataset["table"]
                )

                mapping = validate_schema(
                    dataset["file_path"],
                    schema,
                    dataset["expected_columns"]
                )

                dataset["schema"] = schema
                dataset["mapping"] = mapping

            # Prevent accidental replacement
            existing_counts = {
                dataset["table"]: get_row_count(
                    cursor,
                    dataset["table"]
                )
                for dataset in prepared_datasets
            }

            logger.info(
                "Existing row counts: %s",
                existing_counts
            )

            if any(existing_counts.values()) and not args.replace:
                raise RuntimeError(
                    "Target tables already contain data. "
                    "Use --replace only if you intend "
                    "to reload all three tables."
                )

            # Replace existing rows only when authorized
            if args.replace:

                for table_name in [
                    "txs_edges",
                    "txs_classes",
                    "txs_features"
                ]:

                    cursor.execute(
                        f"DELETE FROM `{table_name}`"
                    )

                    logger.info(
                        "Cleared existing rows: %s",
                        table_name
                    )

            # Import all three datasets
            for dataset in prepared_datasets:

                insert_csv(
                    cursor,
                    dataset["file_path"],
                    dataset["table"],
                    dataset["schema"],
                    dataset["mapping"],
                    dataset["expected_rows"]
                )

            # Verify all row counts before commit
            for dataset in prepared_datasets:

                verify_row_count(
                    cursor,
                    dataset["table"],
                    dataset["expected_rows"]
                )

            connection.commit()

            logger.info(
                "Transaction committed successfully"
            )

            logger.info(
                "GCS to MySQL import completed successfully"
            )

    except Exception:

        if connection is not None:
            connection.rollback()
            logger.error("Transaction rolled back")

        logger.exception("Import failed")

        raise

    finally:

        if cursor is not None:
            cursor.close()

        if connection is not None:
            connection.close()
            logger.info("MySQL connection closed")


if __name__ == "__main__":
    main()
