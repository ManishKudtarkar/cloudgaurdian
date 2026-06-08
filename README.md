# CloudGuardian AI

**Autonomous Cloud Operations & Incident Intelligence Platform**

CloudGuardian AI is an AIOps platform that monitors cloud infrastructure, detects anomalies using machine learning, performs AI-driven root cause analysis, and executes automated remediation — acting as a virtual SRE.

---

## Architecture

```
Telemetry Sources (AWS, K8s, Linux, DBs)
         │
         ▼
   Apache Kafka Event Bus
         │
    ┌────┴────┐
    │         │
    ▼         ▼
Log Analytics  Metric Engine
    │         │
    └────┬────┘
         ▼
  Anomaly Detection (Isolation Forest, Autoencoder, Prophet, LSTM)
         │
         ▼
    AI Agent Layer
    ├── Monitoring Agent
    ├── Investigation Agent
    ├── RCA Agent
    ├── Remediation Agent
    └── FinOps Agent
         │
         ▼
  Dashboard & APIs
```

## Services

| Service | Port | Description |
|---|---|---|
| API Gateway | 8000 | Single entry point, JWT auth, rate limiting |
| Telemetry Service | 8001 | Collects metrics from AWS, K8s, Linux, DBs |
| Log Analytics | 8002 | Parses, enriches, clusters logs |
| Anomaly Detection | 8003 | ML-based anomaly detection |
| AI Agent Service | 8004 | Multi-agent AI system + Copilot |
| RCA Service | 8005 | Root cause analysis engine |
| Remediation Service | 8006 | Automated incident remediation |
| Notification Service | 8007 | Slack, Email, Teams alerts |

## Tech Stack

- **Backend:** Python, FastAPI, Pydantic v2
- **Frontend:** React, TypeScript, Tailwind CSS
- **Streaming:** Apache Kafka
- **Orchestration:** Apache Airflow
- **Databases:** PostgreSQL, Redis, Qdrant (vector DB)
- **ML:** scikit-learn, PyTorch, Prophet
- **AI:** OpenAI GPT-4o-mini, LangGraph
- **Infrastructure:** AWS EKS, Terraform, Docker, Kubernetes
- **Monitoring:** Prometheus, Grafana, Alertmanager

## Quick Start

### Prerequisites
- Docker Desktop
- Python 3.12+
- Node.js 22+

### Local Development

```bash
# 1. Clone and setup
git clone https://github.com/your-org/cloudguardian-ai.git
cd cloudguardian-ai

# 2. Configure environment
cp .env .env.local
# Edit .env.local with your API keys

# 3. Run setup script
bash scripts/setup.sh

# 4. Start all services
docker compose up -d

# 5. Access
# API:      http://localhost:8000
# Docs:     http://localhost:8000/docs
# Frontend: http://localhost:3000
```

### API Documentation

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Key Features

### Anomaly Detection
Four ML models running in ensemble: Isolation Forest (point anomalies), Autoencoder (complex patterns), Prophet (trend forecasting), LSTM (sequential analysis).

### Multi-Agent AI System
- **Monitoring Agent** — observes telemetry and answers natural-language questions
- **Investigation Agent** — gathers evidence (logs, metrics, deployment history)
- **RCA Agent** — determines root cause with confidence score
- **Remediation Agent** — suggests and executes corrective actions
- **FinOps Agent** — identifies cost savings

### Incident Copilot
Chat interface for asking questions like:
- "Why is latency increasing in the payment service?"
- "What changed in the last deployment?"
- "How can I reduce AWS costs?"

### Autonomous Remediation
Three modes: Manual, Semi-Automatic (auto-execute low-risk), Fully Automatic. All actions are logged to an audit trail.

## Deployment

See [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) for full AWS/EKS deployment instructions.

```bash
# Deploy to staging
bash scripts/deploy.sh staging

# Deploy to production
bash scripts/deploy.sh production
```

## Project Structure

```
cloudguardian-ai/
├── api-gateway/              # FastAPI gateway
├── services/
│   ├── telemetry-service/    # Metric collection
│   ├── log-analytics-service/# Log processing
│   ├── anomaly-detection-service/ # ML models
│   ├── ai-agent-service/     # Multi-agent AI
│   ├── rca-service/          # Root cause analysis
│   ├── remediation-service/  # Automated fixes
│   └── notification-service/ # Slack/Email/Teams
├── frontend/                 # React dashboard
├── infrastructure/
│   ├── kubernetes/           # K8s manifests
│   └── terraform/aws/        # AWS IaC
├── monitoring/               # Prometheus/Grafana
├── kafka/                    # Event bus config
├── databases/                # DB configs & migrations
├── airflow/dags/             # ML training pipelines
├── ml-platform/              # Feature store & experiments
├── ci-cd/                    # GitHub Actions workflows
└── scripts/                  # Setup, deploy, backup
```

## License

MIT License — see [LICENSE](LICENSE)

---

*Built with ❤️ by Manish Kudtarkar*
