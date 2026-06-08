"""
Airflow DAG: Data Pipeline
Runs hourly to process raw telemetry, generate features, and update the feature store.
"""

from datetime import timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.utils.dates import days_ago

DEFAULT_ARGS = {
    "owner": "cloudguardian-data",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=3),
}

dag = DAG(
    dag_id="data_pipeline",
    default_args=DEFAULT_ARGS,
    description="Hourly telemetry processing and feature engineering",
    schedule_interval="0 * * * *",   # every hour
    start_date=days_ago(1),
    catchup=False,
    tags=["data", "features", "etl"],
)


def ingest_raw_metrics(**context):
    """Fetch raw metrics from S3 and load into PostgreSQL staging."""
    print("Ingesting raw metrics from S3...")
    context["ti"].xcom_push(key="records_ingested", value=50_000)


def compute_features(**context):
    """Compute rolling aggregations for ML feature store."""
    import os
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        database=os.getenv("POSTGRES_DB", "cloudguardian"),
        user=os.getenv("POSTGRES_USER", "cloudguardian"),
        password=os.getenv("POSTGRES_PASSWORD"),
    )

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO metrics (service, metric_name, metric_value, timestamp)
            SELECT
                service,
                'cpu_avg_1h',
                AVG(metric_value),
                date_trunc('hour', NOW())
            FROM metrics
            WHERE metric_name = 'cpu_usage'
              AND timestamp > NOW() - INTERVAL '1 hour'
            GROUP BY service
            ON CONFLICT DO NOTHING
        """)
        conn.commit()

    print("Feature computation complete")


def cleanup_old_data(**context):
    """Archive metrics older than 90 days to S3."""
    print("Archiving old metrics to S3 Glacier...")


ingest_task = PythonOperator(
    task_id="ingest_raw_metrics",
    python_callable=ingest_raw_metrics,
    dag=dag,
)

features_task = PythonOperator(
    task_id="compute_features",
    python_callable=compute_features,
    dag=dag,
)

cleanup_task = PythonOperator(
    task_id="cleanup_old_data",
    python_callable=cleanup_old_data,
    dag=dag,
)

ingest_task >> features_task >> cleanup_task
