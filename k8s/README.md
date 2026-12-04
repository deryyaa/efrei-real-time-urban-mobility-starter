# Déploiement Kubernetes (K3s sur VM Linux / VPS)

Tous les composants de la plateforme sont déployés de façon déclarative dans le namespace `urban-mobility`.

## Ordre des manifests

| Fichier | Rôle |
|---|---|
| `00-namespace.yaml` | Namespace `urban-mobility` |
| `01-configmap.yaml` | Variables non sensibles (hôtes BDD, ville, cohérence `QUORUM`, URL API) |
| `02-secret.yaml.example` | Modèle de secret (le secret réel `mobility-secrets` est créé hors Git via `kubectl create secret`) |
| `03-postgres.yaml` | StatefulSet PostgreSQL 16 + PVC 2 Gi + script `init.sql` + Service `postgres:5432` |
| `04-cassandra-statefulset.yaml` | **StatefulSet Cassandra 3 réplicas** (`cassandra-0`, `cassandra-1`, `cassandra-2`), stockage persistant 2 Gi/pod, Headless Service `cassandra-headless` |
| `05-cassandra-init-job.yaml` | Job d'initialisation du keyspace `mobility` avec **`RF = 3`** (`NetworkTopologyStrategy`, `datacenter1: 3`) |
| `06-etl-cronjob.yaml` | CronJob ETL toutes les 5 minutes (`*/5 * * * *`) |
| `07-backend.yaml` | Deployment FastAPI (2 réplicas, probes `/api/live` & `/api/health`, annotations Prometheus) + Service `NodePort 30800` |
| `08-frontend.yaml` | Deployment Streamlit (probes `/_stcore/health`) + Service `NodePort 30851` |
| `09-monitoring.yaml` | `kube-state-metrics` + Prometheus (`NodePort 30900`) + Grafana (`NodePort 30300`) |

## Déploiement initial sur la VM Linux (K3s)

```bash
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmap.yaml

# Créer les secrets hors Git
kubectl create secret generic mobility-secrets \
  --namespace urban-mobility \
  --from-literal=POSTGRES_PASSWORD='<MOT_DE_PASSE_FORT>' \
  --from-literal=GF_SECURITY_ADMIN_PASSWORD='<MOT_DE_PASSE_GRAFANA>' \
  --dry-run=client -o yaml | kubectl apply -f -

# Créer la ConfigMap du dashboard Grafana depuis le JSON versionné
kubectl create configmap grafana-dashboard-ops \
  --namespace urban-mobility \
  --from-file=urban-mobility-ops.json=monitoring/grafana/dashboards/urban-mobility-ops.json \
  --dry-run=client -o yaml | kubectl apply -f -

# Déployer les bases de données (PostgreSQL + Cassandra 3 nœuds)
kubectl apply -f k8s/03-postgres.yaml
kubectl apply -f k8s/04-cassandra-statefulset.yaml
kubectl rollout status statefulset/postgres -n urban-mobility --timeout=180s
kubectl rollout status statefulset/cassandra -n urban-mobility --timeout=600s

# Initialiser le keyspace Cassandra RF=3
kubectl apply -f k8s/05-cassandra-init-job.yaml
kubectl wait --for=condition=complete job/cassandra-init-rf3 -n urban-mobility --timeout=180s

# Déployer l'application avec une image versionnée Docker Hub
export DOCKERHUB_USER=<VOTRE_DOCKERHUB>
export IMAGE_TAG=<TAG_OU_COMMIT>
for f in k8s/06-etl-cronjob.yaml k8s/07-backend.yaml k8s/08-frontend.yaml; do
  sed -e "s/__DOCKERHUB_USER__/${DOCKERHUB_USER}/g" -e "s/__IMAGE_TAG__/${IMAGE_TAG}/g" "$f" | kubectl apply -f -
done

# Lancer une première collecte immédiatement (sans attendre le CronJob)
kubectl create job --from=cronjob/mobility-etl etl-initial-run -n urban-mobility

# Déployer Prometheus + Grafana + kube-state-metrics
kubectl apply -f k8s/09-monitoring.yaml
```

## Procédure de mise à jour et de retour arrière (Rollback)

```bash
# Mise à jour vers un nouveau tag d'image
kubectl set image deployment/backend backend=${DOCKERHUB_USER}/urban-mobility-backend:${NEW_TAG} -n urban-mobility
kubectl set image deployment/frontend frontend=${DOCKERHUB_USER}/urban-mobility-frontend:${NEW_TAG} -n urban-mobility
kubectl rollout status deployment/backend -n urban-mobility
kubectl rollout status deployment/frontend -n urban-mobility

# Consulter l'historique des révisions
kubectl rollout history deployment/backend -n urban-mobility

# Retour immédiat à la version précédente en cas d'incident
kubectl rollout undo deployment/backend -n urban-mobility
kubectl rollout undo deployment/frontend -n urban-mobility
```

## Exécution des 5 scénarios Cassandra (RF = 3)

```bash
chmod +x k8s/cassandra-tests/run_consistency_tests.sh
./k8s/cassandra-tests/run_consistency_tests.sh | tee cassandra_test_report.txt
```
