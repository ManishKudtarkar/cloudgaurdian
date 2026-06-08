#!/usr/bin/env bash
# CloudGuardian AI - Monitoring Stack Setup Script
# Deploys Prometheus, Grafana, Alertmanager via Helm
set -euo pipefail

NAMESPACE="monitoring"

echo "============================================"
echo "  CloudGuardian AI - Monitoring Setup"
echo "============================================"

# Add Helm repos
echo "Adding Helm repositories..."
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

# Create namespace
kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -

# Deploy Prometheus
echo ""
echo "Deploying Prometheus..."
helm upgrade --install prometheus prometheus-community/kube-prometheus-stack \
  --namespace "$NAMESPACE" \
  --set prometheus.prometheusSpec.scrapeInterval=15s \
  --set prometheus.prometheusSpec.retention=30d \
  --set prometheus.prometheusSpec.storageSpec.volumeClaimTemplate.spec.storageClassName=gp2 \
  --set prometheus.prometheusSpec.storageSpec.volumeClaimTemplate.spec.resources.requests.storage=50Gi \
  --set grafana.adminPassword="${GRAFANA_PASSWORD:-cloudguardian-admin}" \
  --set grafana.persistence.enabled=true \
  --set grafana.persistence.size=10Gi \
  --wait

# Apply custom Prometheus config
echo ""
echo "Applying custom Prometheus configuration..."
kubectl create configmap prometheus-config \
  --from-file=monitoring/prometheus/prometheus.yml \
  --from-file=monitoring/prometheus/alert_rules.yml \
  --namespace "$NAMESPACE" \
  --dry-run=client -o yaml | kubectl apply -f -

# Apply Grafana datasources
echo ""
echo "Configuring Grafana datasources..."
kubectl create configmap grafana-datasources \
  --from-file=monitoring/grafana/datasources.yml \
  --namespace "$NAMESPACE" \
  --dry-run=client -o yaml | kubectl apply -f -

# Deploy Loki for log aggregation
echo ""
echo "Deploying Loki..."
helm upgrade --install loki grafana/loki-stack \
  --namespace "$NAMESPACE" \
  --set loki.persistence.enabled=true \
  --set loki.persistence.size=20Gi \
  --wait

echo ""
echo "============================================"
echo "  Monitoring stack deployed!"
echo ""
echo "  Access Grafana:"
echo "    kubectl port-forward svc/prometheus-grafana 3001:80 -n $NAMESPACE"
echo "    URL: http://localhost:3001"
echo "    User: admin"
echo "    Pass: \$GRAFANA_PASSWORD"
echo "============================================"
