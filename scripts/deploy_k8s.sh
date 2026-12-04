#!/usr/bin/env bash
# =============================================================================
# Script de déploiement déclaratif sur Kubernetes (K3s)
# Appelé automatiquement par Jenkins (Stage 7) ou manuellement sur la VM.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
NS="urban-mobility"

: "${DOCKERHUB_USER:?Variable DOCKERHUB_USER requise}"
: "${IMAGE_TAG:?Variable IMAGE_TAG requise}"

echo "=== Déploiement Urban Mobility (${DOCKERHUB_USER}/*:${IMAGE_TAG}) ==="

kubectl apply -f "${ROOT_DIR}/k8s/00-namespace.yaml"
kubectl apply -f "${ROOT_DIR}/k8s/01-configmap.yaml"

# Vérification que le secret hors-Git existe bien
if ! kubectl get secret mobility-secrets -n "${NS}" >/dev/null 2>&1; then
  echo "ERREUR : le Secret 'mobility-secrets' n'existe pas dans le namespace '${NS}'."
  echo "Créez-le d'abord manuellement via kubectl create secret generic mobility-secrets ..."
  exit 1
fi

# Provisioning de la ConfigMap du dashboard Grafana
kubectl create configmap grafana-dashboard-ops \
  --namespace "${NS}" \
  --from-file=urban-mobility-ops.json="${ROOT_DIR}/monitoring/grafana/dashboards/urban-mobility-ops.json" \
  --dry-run=client -o yaml | kubectl apply -f -

# 1. Bases de données (PostgreSQL + Cassandra 3 nœuds)
kubectl apply -f "${ROOT_DIR}/k8s/03-postgres.yaml"
kubectl apply -f "${ROOT_DIR}/k8s/04-cassandra-statefulset.yaml"

echo "Attente de PostgreSQL..."
kubectl rollout status statefulset/postgres -n "${NS}" --timeout=180s

echo "Attente du cluster Cassandra (3 nœuds)..."
kubectl rollout status statefulset/cassandra -n "${NS}" --timeout=600s

# 2. Initialisation du keyspace RF=3 (idempotent)
if ! kubectl get job cassandra-init-rf3 -n "${NS}" >/dev/null 2>&1; then
  kubectl apply -f "${ROOT_DIR}/k8s/05-cassandra-init-job.yaml"
  kubectl wait --for=condition=complete job/cassandra-init-rf3 -n "${NS}" --timeout=240s
fi

# 3. Composants applicatifs versionnés (ETL CronJob, Backend, Frontend)
for manifest in 06-etl-cronjob.yaml 07-backend.yaml 08-frontend.yaml; do
  sed -e "s/__DOCKERHUB_USER__/${DOCKERHUB_USER}/g" \
      -e "s/__IMAGE_TAG__/${IMAGE_TAG}/g" \
      "${ROOT_DIR}/k8s/${manifest}" | kubectl apply -f -
done

# 4. Monitoring Prometheus + Grafana + kube-state-metrics
kubectl apply -f "${ROOT_DIR}/k8s/09-monitoring.yaml"

# 5. Déclenchement d'une collecte ETL immédiate si aucune exécution réussie récente
JOB_NAME="etl-deploy-$(date +%s)"
kubectl create job --from=cronjob/mobility-etl "${JOB_NAME}" -n "${NS}" || true

echo "Attente des déploiements applicatifs..."
kubectl rollout status deployment/backend -n "${NS}" --timeout=180s
kubectl rollout status deployment/frontend -n "${NS}" --timeout=180s
kubectl rollout status deployment/prometheus -n "${NS}" --timeout=180s
kubectl rollout status deployment/grafana -n "${NS}" --timeout=180s

echo "=== Déploiement terminé avec succès (${IMAGE_TAG}) ==="
