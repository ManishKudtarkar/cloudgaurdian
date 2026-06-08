# CloudGuardian AI - S3 Buckets

variable "project" { default = "cloudguardian" }
variable "environment" { default = "production" }
variable "account_id" {}

locals {
  tags = {
    Project     = var.project
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# Raw logs bucket
resource "aws_s3_bucket" "raw_logs" {
  bucket = "${var.project}-raw-logs-${var.account_id}"
  tags   = merge(local.tags, { Name = "raw-logs" })
}

resource "aws_s3_bucket_versioning" "raw_logs" {
  bucket = aws_s3_bucket.raw_logs.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "raw_logs" {
  bucket = aws_s3_bucket.raw_logs.id

  rule {
    id     = "transition-to-ia"
    status = "Enabled"

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "GLACIER"
    }

    expiration {
      days = 365
    }
  }
}

# ML datasets bucket
resource "aws_s3_bucket" "ml_datasets" {
  bucket = "${var.project}-ml-datasets-${var.account_id}"
  tags   = merge(local.tags, { Name = "ml-datasets" })
}

resource "aws_s3_bucket_versioning" "ml_datasets" {
  bucket = aws_s3_bucket.ml_datasets.id
  versioning_configuration { status = "Enabled" }
}

# Backups bucket
resource "aws_s3_bucket" "backups" {
  bucket = "${var.project}-backups-${var.account_id}"
  tags   = merge(local.tags, { Name = "backups" })
}

resource "aws_s3_bucket_versioning" "backups" {
  bucket = aws_s3_bucket.backups.id
  versioning_configuration { status = "Enabled" }
}

# Encryption for all buckets
resource "aws_s3_bucket_server_side_encryption_configuration" "raw_logs" {
  bucket = aws_s3_bucket.raw_logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "ml_datasets" {
  bucket = aws_s3_bucket.ml_datasets.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
  }
}

# Block public access
resource "aws_s3_bucket_public_access_block" "raw_logs" {
  bucket                  = aws_s3_bucket.raw_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "raw_logs_bucket"   { value = aws_s3_bucket.raw_logs.bucket }
output "ml_datasets_bucket" { value = aws_s3_bucket.ml_datasets.bucket }
output "backups_bucket"    { value = aws_s3_bucket.backups.bucket }
