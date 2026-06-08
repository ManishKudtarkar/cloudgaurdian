# CloudGuardian AI - RDS PostgreSQL

variable "vpc_id" {}
variable "private_subnet_ids" { type = list(string) }
variable "project" { default = "cloudguardian" }
variable "environment" { default = "production" }
variable "db_password" { sensitive = true }

locals {
  tags = {
    Project     = var.project
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# DB Subnet Group
resource "aws_db_subnet_group" "main" {
  name       = "${var.project}-db-subnet-group"
  subnet_ids = var.private_subnet_ids
  tags       = merge(local.tags, { Name = "${var.project}-db-subnet-group" })
}

# Security Group
resource "aws_security_group" "rds" {
  name        = "${var.project}-rds-sg"
  description = "Security group for CloudGuardian RDS"
  vpc_id      = var.vpc_id

  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/16"]   # Only from within VPC
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = merge(local.tags, { Name = "${var.project}-rds-sg" })
}

# RDS PostgreSQL Instance
resource "aws_db_instance" "main" {
  identifier        = "${var.project}-postgres"
  engine            = "postgres"
  engine_version    = "16.2"
  instance_class    = "db.t3.medium"
  allocated_storage = 100
  storage_type      = "gp3"
  storage_encrypted = true

  db_name  = "cloudguardian"
  username = "cloudguardian"
  password = var.db_password

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.rds.id]

  multi_az               = true
  publicly_accessible    = false
  deletion_protection    = true
  skip_final_snapshot    = false
  final_snapshot_identifier = "${var.project}-final-snapshot"

  backup_retention_period   = 30
  backup_window             = "03:00-04:00"
  maintenance_window        = "Sun:04:00-Sun:05:00"

  monitoring_interval          = 60
  monitoring_role_arn          = aws_iam_role.rds_monitoring.arn
  performance_insights_enabled = true

  auto_minor_version_upgrade = true

  tags = merge(local.tags, { Name = "${var.project}-postgres" })
}

# Read Replica
resource "aws_db_instance" "replica" {
  identifier          = "${var.project}-postgres-replica"
  replicate_source_db = aws_db_instance.main.id
  instance_class      = "db.t3.medium"
  publicly_accessible = false
  skip_final_snapshot = true

  tags = merge(local.tags, { Name = "${var.project}-postgres-replica" })
}

# Monitoring Role
resource "aws_iam_role" "rds_monitoring" {
  name = "${var.project}-rds-monitoring-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "monitoring.rds.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "rds_monitoring" {
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
  role       = aws_iam_role.rds_monitoring.name
}

output "db_endpoint" { value = aws_db_instance.main.endpoint }
output "db_name"     { value = aws_db_instance.main.db_name }
