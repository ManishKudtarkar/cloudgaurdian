#!/usr/bin/env bash
# CloudGuardian AI - Database Backup Script
# Runs daily via cron or Airflow
set -euo pipefail

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/tmp/cloudguardian-backups"
S3_BUCKET="${BACKUPS_BUCKET:-cloudguardian-backups}"
REGION="${AWS_REGION:-ap-south-1}"
RETENTION_DAYS=30

echo "[$(date -u)] Starting CloudGuardian backup..."

mkdir -p "$BACKUP_DIR"

# PostgreSQL backup
echo "Backing up PostgreSQL..."
PGPASSWORD="${POSTGRES_PASSWORD}" \
  pg_dump \
    -h "${POSTGRES_HOST:-localhost}" \
    -U "${POSTGRES_USER:-cloudguardian}" \
    -d "${POSTGRES_DB:-cloudguardian}" \
    --format=custom \
    --compress=9 \
    -f "$BACKUP_DIR/postgres_${TIMESTAMP}.dump"

echo "[OK] PostgreSQL backup complete: postgres_${TIMESTAMP}.dump"

# Upload to S3
echo "Uploading backup to S3..."
aws s3 cp \
  "$BACKUP_DIR/postgres_${TIMESTAMP}.dump" \
  "s3://${S3_BUCKET}/postgres/${TIMESTAMP}/postgres_${TIMESTAMP}.dump" \
  --region "$REGION" \
  --storage-class STANDARD_IA

echo "[OK] Backup uploaded to S3"

# Clean up local backup
rm -f "$BACKUP_DIR/postgres_${TIMESTAMP}.dump"

# Remove old S3 backups (> retention days)
echo "Cleaning up old backups (>${RETENTION_DAYS} days)..."
CUTOFF=$(date -d "-${RETENTION_DAYS} days" +%Y-%m-%d 2>/dev/null || date -v"-${RETENTION_DAYS}d" +%Y-%m-%d)
aws s3 ls "s3://${S3_BUCKET}/postgres/" | while read -r line; do
  FOLDER=$(echo "$line" | awk '{print $2}' | tr -d '/')
  BACKUP_DATE="${FOLDER:0:8}"
  BACKUP_DATE_FMT="${BACKUP_DATE:0:4}-${BACKUP_DATE:4:2}-${BACKUP_DATE:6:2}"
  if [[ "$BACKUP_DATE_FMT" < "$CUTOFF" ]]; then
    echo "  Removing old backup: $FOLDER"
    aws s3 rm "s3://${S3_BUCKET}/postgres/${FOLDER}/" --recursive --region "$REGION"
  fi
done

echo "[$(date -u)] Backup completed successfully"
