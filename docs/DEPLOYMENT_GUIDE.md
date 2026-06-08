# CloudGuardian AI - Deployment Guide

## Version

1.0

## Environment

* Local Development
* Staging
* Production

---

# Overview

CloudGuardian AI is deployed using:

* AWS Cloud Infrastructure
* Kubernetes (EKS)
* Docker Containers
* Terraform Infrastructure as Code
* GitHub Actions CI/CD
* Prometheus & Grafana Monitoring

---

# Deployment Architecture

```text
Users
   |
   ▼
CloudFront
   |
   ▼
AWS ALB
   |
   ▼
Kubernetes Ingress
   |
   ▼
API Gateway
   |
   ├── Telemetry Service
   ├── Log Analytics Service
   ├── Anomaly Detection Service
   ├── RCA Service
   ├── AI Agent Service
   ├── Remediation Service
   └── Notification Service

   |
   ▼

Kafka Cluster
Redis
PostgreSQL
Vector Database
Prometheus
Grafana
```

---

# Prerequisites

## Local Machine

Install:

* Git
* Docker Desktop
* kubectl
* Helm
* AWS CLI
* Terraform
* Python 3.12+
* Node.js 22+

Verify installations:

```bash
docker --version
kubectl version --client
terraform version
aws --version
node -v
python --version
```

---

# AWS Infrastructure Setup

## Create AWS Account

Required Services:

* EKS
* EC2
* S3
* IAM
* CloudWatch
* ECR
* Route53
* ACM
* RDS

---

# Configure AWS CLI

```bash
aws configure
```

Provide:

```text
AWS Access Key
AWS Secret Key
Region
Output Format
```

Example:

```text
Region = ap-south-1
```

---

# Infrastructure Provisioning

Navigate to Terraform directory.

```bash
cd infrastructure/terraform/aws
```

Initialize Terraform.

```bash
terraform init
```

Validate configuration.

```bash
terraform validate
```

Review deployment plan.

```bash
terraform plan
```

Deploy infrastructure.

```bash
terraform apply
```

Resources Created:

* VPC
* Public Subnets
* Private Subnets
* NAT Gateway
* EKS Cluster
* RDS PostgreSQL
* S3 Buckets
* IAM Roles
* Security Groups

---

# Create ECR Repositories

Example:

```bash
aws ecr create-repository \
--repository-name cloudguardian-api
```

Repeat for all services.

Repositories:

* cloudguardian-api
* telemetry-service
* log-analytics-service
* anomaly-service
* rca-service
* ai-agent-service
* remediation-service

---

# Build Docker Images

Example:

```bash
docker build -t cloudguardian-api .
```

Tag image.

```bash
docker tag cloudguardian-api:latest \
ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/cloudguardian-api:latest
```

Push image.

```bash
docker push ACCOUNT_ID.dkr.ecr.ap-south-1.amazonaws.com/cloudguardian-api:latest
```

Repeat for all microservices.

---

# Kubernetes Cluster Deployment

Update kubeconfig.

```bash
aws eks update-kubeconfig \
--region ap-south-1 \
--name cloudguardian-cluster
```

Verify access.

```bash
kubectl get nodes
```

Expected:

```text
STATUS = Ready
```

---

# Namespace Creation

Deploy namespaces.

```bash
kubectl apply -f infrastructure/kubernetes/namespaces/
```

Namespaces:

```text
cloudguardian
monitoring
kafka
airflow
database
```

---

# Database Deployment

## PostgreSQL

Deploy:

```bash
kubectl apply -f databases/postgres/
```

Verify:

```bash
kubectl get pods
```

---

## Redis

Deploy:

```bash
kubectl apply -f databases/redis/
```

---

## Vector Database

Deploy Qdrant.

```bash
kubectl apply -f databases/vector_db/
```

---

# Kafka Deployment

Install Kafka.

```bash
helm install kafka bitnami/kafka
```

Verify:

```bash
kubectl get pods
```

Create Topics:

```bash
metrics-topic
logs-topic
alerts-topic
incidents-topic
audit-topic
remediation-topic
```

---

# Deploy Backend Services

Deploy all services.

```bash
kubectl apply -f infrastructure/kubernetes/deployments/
```

Services deployed:

* API Gateway
* Telemetry Service
* Log Analytics Service
* Anomaly Detection Service
* RCA Service
* AI Agent Service
* Notification Service
* Remediation Service

Verify:

```bash
kubectl get deployments
```

---

# Frontend Deployment

Build React application.

```bash
npm install
npm run build
```

Create Docker image.

```bash
docker build -t cloudguardian-frontend .
```

Push to ECR.

Deploy to Kubernetes.

```bash
kubectl apply -f frontend/k8s/
```

---

# Configure Ingress

Deploy ingress.

```bash
kubectl apply -f infrastructure/kubernetes/ingress/
```

Example Domain:

```text
dashboard.cloudguardian.ai
api.cloudguardian.ai
```

---

# SSL Configuration

Request certificate.

```bash
AWS Certificate Manager
```

Attach certificate to:

* Application Load Balancer
* CloudFront

Enable HTTPS.

---

# Monitoring Setup

## Prometheus

Deploy:

```bash
helm install prometheus prometheus-community/prometheus
```

---

## Grafana

Deploy:

```bash
helm install grafana grafana/grafana
```

Access:

```text
https://grafana.cloudguardian.ai
```

---

# Logging

Install Loki.

```bash
helm install loki grafana/loki-stack
```

Features:

* Centralized Logs
* Log Search
* Incident Correlation

---

# OpenTelemetry

Deploy collectors.

Collect:

* Metrics
* Traces
* Logs

Export To:

* Prometheus
* Grafana
* AI Analysis Engine

---

# Environment Variables

Example:

```env
ENVIRONMENT=production

POSTGRES_HOST=
POSTGRES_PORT=
POSTGRES_USER=
POSTGRES_PASSWORD=

REDIS_HOST=
REDIS_PORT=

KAFKA_BOOTSTRAP_SERVERS=

OPENAI_API_KEY=

AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_REGION=ap-south-1
```

Store secrets using:

```text
AWS Secrets Manager
```

Never commit secrets to GitHub.

---

# CI/CD Pipeline

Workflow:

Developer Push

↓

GitHub Actions

↓

Lint

↓

Unit Tests

↓

Build Docker Images

↓

Push To ECR

↓

Deploy To EKS

↓

Smoke Tests

↓

Production

---

# Scaling

Scale deployment.

```bash
kubectl scale deployment telemetry-service \
--replicas=10
```

Enable autoscaling.

```bash
kubectl autoscale deployment telemetry-service \
--cpu-percent=70 \
--min=2 \
--max=20
```

---

# Backup Strategy

## PostgreSQL

Daily Backup

```bash
pg_dump
```

Store In:

```text
AWS S3
```

Retention:

```text
30 Days
```

---

# Disaster Recovery

Recovery Objectives:

RPO = 15 Minutes

RTO = 30 Minutes

Strategies:

* Multi-AZ RDS
* Kafka Replication
* Cross-Region Backups
* S3 Versioning

---

# Health Checks

Application:

```bash
GET /health
```

Database:

```bash
GET /db-health
```

Kafka:

```bash
GET /kafka-health
```

AI Services:

```bash
GET /ai-health
```

---

# Production Readiness Checklist

Infrastructure

* VPC Configured
* EKS Running
* RDS Running
* S3 Configured

Security

* TLS Enabled
* IAM Policies Applied
* Secrets Manager Enabled

Monitoring

* Prometheus Installed
* Grafana Installed
* Alerts Configured

Reliability

* Backups Enabled
* Auto Scaling Enabled
* Disaster Recovery Tested

CI/CD

* GitHub Actions Running
* Automated Deployments Enabled

---

# Expected Production Capacity

Nodes: 50+

Pods: 200+

Events/Day: 1,000,000+

Concurrent Users: 10,000+

Incident Detection Latency: < 10 Seconds

Dashboard Response Time: < 3 Seconds

System Availability: 99.9%
