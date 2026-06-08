#!/usr/bin/env bash
# CloudGuardian AI - Local Development Setup Script
set -euo pipefail

echo "============================================"
echo "  CloudGuardian AI - Setup Script"
echo "============================================"

# Check prerequisites
check_cmd() {
  if ! command -v "$1" &>/dev/null; then
    echo "[ERROR] $1 is not installed. Please install it first."
    exit 1
  fi
  echo "[OK] $1 found"
}

echo ""
echo "Checking prerequisites..."
check_cmd docker
check_cmd python3
check_cmd node
check_cmd npm

# Create virtual environment
echo ""
echo "Setting up Python virtual environment..."
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate

# Install Python dependencies for all services
echo ""
echo "Installing Python dependencies..."
pip install --upgrade pip -q

SERVICES=(
  "api-gateway"
  "services/telemetry-service"
  "services/log-analytics-service"
  "services/anomaly-detection-service"
  "services/ai-agent-service"
  "services/rca-service"
  "services/remediation-service"
  "services/notification-service"
)

for svc in "${SERVICES[@]}"; do
  if [ -f "$svc/requirements.txt" ]; then
    echo "  Installing $svc dependencies..."
    pip install -r "$svc/requirements.txt" -q
  fi
done

# Install frontend dependencies
echo ""
echo "Installing frontend dependencies..."
cd frontend && npm install --silent && cd ..

# Copy env template
if [ ! -f ".env.local" ]; then
  cp .env .env.local
  echo ""
  echo "[INFO] Created .env.local — please fill in your API keys and passwords"
fi

# Start Docker services
echo ""
echo "Starting Docker infrastructure (Postgres, Redis, Kafka)..."
docker compose up -d postgres redis kafka

echo ""
echo "Waiting for services to be ready..."
sleep 15

# Run DB migrations
echo ""
echo "Running database initialisation..."
PGPASSWORD="${POSTGRES_PASSWORD:-change_me_in_production}" \
  psql -h "${POSTGRES_HOST:-localhost}" \
       -U "${POSTGRES_USER:-cloudguardian}" \
       -d "${POSTGRES_DB:-cloudguardian}" \
       -f databases/postgres/init.sql 2>/dev/null || echo "[WARN] DB init skipped (check credentials)"

echo ""
echo "============================================"
echo "  Setup Complete!"
echo ""
echo "  Start services:"
echo "    docker compose up -d"
echo ""
echo "  API Gateway:   http://localhost:8000"
echo "  API Docs:      http://localhost:8000/docs"
echo "  Frontend:      http://localhost:3000"
echo "  Grafana:       http://localhost:3001"
echo "  Prometheus:    http://localhost:9090"
echo "============================================"
