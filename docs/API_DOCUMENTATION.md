# CloudGuardian AI - API Documentation

## Version

1.0

## Base URL

Development

```text
http://localhost:8000/api/v1
```

Staging

```text
https://staging-api.cloudguardian.ai/api/v1
```

Production

```text
https://api.cloudguardian.ai/api/v1
```

---

# Authentication

CloudGuardian uses JWT-based authentication.

## Login

### Endpoint

```http
POST /auth/login
```

### Request

```json
{
  "email": "admin@cloudguardian.ai",
  "password": "SecurePassword123"
}
```

### Response

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

---

## Current User

### Endpoint

```http
GET /auth/me
```

### Headers

```http
Authorization: Bearer <JWT_TOKEN>
```

### Response

```json
{
  "id": "user_001",
  "name": "Manish Kudtarkar",
  "role": "admin"
}
```

---

# User Management API

## Create User

### Endpoint

```http
POST /users
```

### Request

```json
{
  "name": "John Doe",
  "email": "john@example.com",
  "role": "sre"
}
```

### Response

```json
{
  "message": "User created successfully",
  "user_id": "usr_12345"
}
```

---

## List Users

### Endpoint

```http
GET /users
```

### Response

```json
[
  {
    "id": "usr_123",
    "name": "John Doe",
    "role": "sre"
  }
]
```

---

# Telemetry API

## Submit Metrics

### Endpoint

```http
POST /telemetry/metrics
```

### Request

```json
{
  "service": "payment-api",
  "cpu_usage": 75.2,
  "memory_usage": 62.8,
  "timestamp": "2026-06-08T12:00:00Z"
}
```

### Response

```json
{
  "message": "Metric accepted"
}
```

---

## Submit Logs

### Endpoint

```http
POST /telemetry/logs
```

### Request

```json
{
  "service": "auth-service",
  "level": "ERROR",
  "message": "Database timeout",
  "timestamp": "2026-06-08T12:00:00Z"
}
```

### Response

```json
{
  "message": "Log ingested successfully"
}
```

---

# Monitoring API

## Service Health

### Endpoint

```http
GET /monitoring/services
```

### Response

```json
[
  {
    "service": "auth-service",
    "status": "healthy"
  },
  {
    "service": "payment-service",
    "status": "degraded"
  }
]
```

---

## Service Metrics

### Endpoint

```http
GET /monitoring/services/{service_id}/metrics
```

### Response

```json
{
  "cpu": 64.5,
  "memory": 71.2,
  "latency": 120,
  "error_rate": 0.3
}
```

---

# Incident Management API

## Create Incident

### Endpoint

```http
POST /incidents
```

### Request

```json
{
  "title": "Database Latency Spike",
  "severity": "high"
}
```

### Response

```json
{
  "incident_id": "INC-1001",
  "status": "open"
}
```

---

## List Incidents

### Endpoint

```http
GET /incidents
```

### Query Parameters

```text
status=open
severity=high
```

### Response

```json
[
  {
    "incident_id": "INC-1001",
    "severity": "high",
    "status": "open"
  }
]
```

---

## Get Incident Details

### Endpoint

```http
GET /incidents/{incident_id}
```

### Response

```json
{
  "incident_id": "INC-1001",
  "status": "investigating",
  "severity": "high",
  "created_at": "2026-06-08T12:00:00Z"
}
```

---

## Close Incident

### Endpoint

```http
PATCH /incidents/{incident_id}/close
```

### Response

```json
{
  "message": "Incident closed"
}
```

---

# AI Root Cause Analysis API

## Generate RCA

### Endpoint

```http
POST /ai/rca
```

### Request

```json
{
  "incident_id": "INC-1001"
}
```

### Response

```json
{
  "root_cause": "Database connection pool saturation",
  "confidence": 0.93,
  "recommendation": "Increase pool size"
}
```

---

## Incident Summary

### Endpoint

```http
GET /ai/incidents/{incident_id}/summary
```

### Response

```json
{
  "summary": "API latency increased because database resources were exhausted."
}
```

---

# AI Copilot API

## Ask AI Assistant

### Endpoint

```http
POST /ai/copilot/chat
```

### Request

```json
{
  "message": "Why is latency increasing in payment service?"
}
```

### Response

```json
{
  "answer": "Latency is caused by high database wait time after deployment v2.3."
}
```

---

# Remediation API

## Suggested Actions

### Endpoint

```http
GET /remediation/{incident_id}/suggestions
```

### Response

```json
[
  {
    "action": "Scale Kubernetes Deployment",
    "risk": "low"
  }
]
```

---

## Execute Remediation

### Endpoint

```http
POST /remediation/execute
```

### Request

```json
{
  "incident_id": "INC-1001",
  "action": "scale_k8s"
}
```

### Response

```json
{
  "status": "executed",
  "execution_id": "EXEC-5001"
}
```

---

# FinOps API

## Cost Analysis

### Endpoint

```http
GET /finops/cost-analysis
```

### Response

```json
{
  "monthly_cost": 2450,
  "projected_cost": 2780,
  "currency": "USD"
}
```

---

## Optimization Recommendations

### Endpoint

```http
GET /finops/recommendations
```

### Response

```json
[
  {
    "service": "EC2",
    "recommendation": "Resize instance type",
    "estimated_savings": 150
  }
]
```

---

# Notification API

## Send Notification

### Endpoint

```http
POST /notifications/send
```

### Request

```json
{
  "channel": "slack",
  "message": "Critical incident detected"
}
```

### Response

```json
{
  "status": "sent"
}
```

---

# Dashboard API

## Overview Statistics

### Endpoint

```http
GET /dashboard/overview
```

### Response

```json
{
  "active_incidents": 12,
  "healthy_services": 48,
  "anomalies_detected_today": 76,
  "automated_fixes": 24
}
```

---

# Health Check APIs

## Application Health

### Endpoint

```http
GET /health
```

### Response

```json
{
  "status": "healthy"
}
```

---

## Database Health

### Endpoint

```http
GET /db-health
```

### Response

```json
{
  "status": "healthy"
}
```

---

## Kafka Health

### Endpoint

```http
GET /kafka-health
```

### Response

```json
{
  "status": "healthy"
}
```

---

# Error Responses

## Unauthorized

```json
{
  "error": "Unauthorized",
  "code": 401
}
```

---

## Forbidden

```json
{
  "error": "Forbidden",
  "code": 403
}
```

---

## Resource Not Found

```json
{
  "error": "Incident not found",
  "code": 404
}
```

---

## Internal Server Error

```json
{
  "error": "Unexpected server error",
  "code": 500
}
```

---

# Rate Limiting

Default Limits

```text
100 Requests / Minute / User
```

AI Endpoints

```text
20 Requests / Minute / User
```

Remediation Endpoints

```text
10 Requests / Minute / User
```

---

# API Versioning

Current Version

```text
v1
```

Future Versions

```text
v2
v3
```

Version Format

```http
/api/v1/
/api/v2/
```

---

# OpenAPI Documentation

Swagger UI

```text
https://api.cloudguardian.ai/docs
```

ReDoc

```text
https://api.cloudguardian.ai/redoc
```
