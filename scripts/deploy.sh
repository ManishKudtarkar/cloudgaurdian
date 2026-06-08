#!/usr/bin/env bash
# CloudGuardian AI - Kubernetes Deployment Script
set -euo pipefail

ENVIRONMENT="${1:-staging}"
REGION="${AWS_REGION:-ap-south-1}"
CLUSTER="${EKS_CLUSTER:-cloudguardian-cluster}"
NAMESPACE="${K8S_NAMESPACE:-cloudguardian}"
IMAGE_TAG="${GITHUB_SHA:-latest}"

echo "============================================"
echo "  CloudGuardian AI - Deploy to $ENVIRONMENT"
echo "  Cluster: $CLUSTER"
echo "  Namespace: $NAMESPACE"
echo "  Image tag: $IMAGE_TAG"
echo "============================================"

# Verify kubectl access
echo ""
echo "Configuring kubectl..."
aws eks update-kubeconfig --region "$REGION" --name "$CLUSTER"
kubectl get nodes

# Apply namespaces
echo ""
echo "Creating namespaces..."
kubectl apply -f infrastructure/kubernetes/namespaces/namespaces.yaml

# Apply ConfigMap and Secrets
echo ""
echo "Applying configuration..."
kubectl apply -f infrastructure/kubernetes/secrets/secrets.yaml -n "$NAMESPACE"

# Update image tags
echo ""
echo "Updating image tags to $IMAGE_TAG..."
find infrastructure/kubernetes/deployments/ -name "*.yaml" -exec \
  sed -i "s|:latest|:${IMAGE_TAG}|g" {} \;

# Deploy services
echo ""
echo "Deploying services..."
kubectl apply -f infrastructure/kubernetes/deployments/ -n "$NAMESPACE"
kubectl apply -f infrastructure/kubernetes/services/ -n "$NAMESPACE"

# Configure ingress
echo ""
echo "Configuring ingress..."
kubectl apply -f infrastructure/kubernetes/ingress/ -n "$NAMESPACE"

# Wait for rollouts
echo ""
echo "Waiting for rollouts to complete..."
DEPLOYMENTS=(
  api-gateway
  telemetry-service
  log-analytics-service
  anomaly-detection-service
  ai-agent-service
  rca-service
  remediation-service
  notification-service
)

for dep in "${DEPLOYMENTS[@]}"; do
  echo "  Waiting for $dep..."
  kubectl rollout status deployment/"$dep" -n "$NAMESPACE" --timeout=300s
done

# Health checks
echo ""
echo "Running health checks..."
for dep in "${DEPLOYMENTS[@]}"; do
  PODS=$(kubectl get pods -n "$NAMESPACE" -l app="$dep" --field-selector=status.phase=Running -o name | wc -l)
  if [ "$PODS" -gt 0 ]; then
    echo "  [OK] $dep — $PODS pod(s) running"
  else
    echo "  [WARN] $dep — no running pods found"
  fi
done

echo ""
echo "============================================"
echo "  Deployment to $ENVIRONMENT complete!"
echo "============================================"
