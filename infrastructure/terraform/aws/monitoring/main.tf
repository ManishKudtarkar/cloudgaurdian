# CloudGuardian AI - AWS Monitoring Infrastructure

variable "project" { default = "cloudguardian" }
variable "environment" { default = "production" }
variable "vpc_id" {}
variable "sns_email" { default = "ops@cloudguardian.ai" }

locals {
  tags = {
    Project     = var.project
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# SNS Topic for CloudWatch Alerts
resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
  tags = local.tags
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.sns_email
}

# CloudWatch Alarms
resource "aws_cloudwatch_metric_alarm" "high_cpu" {
  alarm_name          = "${var.project}-high-cpu"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/EC2"
  period              = 300
  statistic           = "Average"
  threshold           = 90
  alarm_description   = "EC2 CPU utilisation above 90%"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
  tags                = local.tags
}

resource "aws_cloudwatch_metric_alarm" "rds_connections" {
  alarm_name          = "${var.project}-rds-connections"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "DatabaseConnections"
  namespace           = "AWS/RDS"
  period              = 120
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "RDS connection count above 80"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  tags                = local.tags
}

# CloudWatch Log Groups
resource "aws_cloudwatch_log_group" "app_logs" {
  name              = "/cloudguardian/application"
  retention_in_days = 30
  tags              = local.tags
}

resource "aws_cloudwatch_log_group" "eks_logs" {
  name              = "/aws/eks/${var.project}-cluster/cluster"
  retention_in_days = 30
  tags              = local.tags
}

output "sns_topic_arn" { value = aws_sns_topic.alerts.arn }
output "log_group_app" { value = aws_cloudwatch_log_group.app_logs.name }
