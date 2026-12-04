# Supervision technique — Prometheus & Grafana

## Différence entre Dashboard Métier et Supervision Technique

| Critère | Dashboard Métier (`frontend/` — Streamlit) | Supervision Technique (`monitoring/` — Prometheus & Grafana) |
|---|---|---|
| **Public cible** | Équipes opérationnelles mobilité urbaine | Équipes DevOps / SRE / exploitation |
| **Question répondue** | *Où sont les vélos à batterie < 20 % à Paris ? Quelle est l'autonomie moyenne ?* | *L'API répond-elle vite et sans erreur ? Les 3 nœuds Cassandra sont-ils UP ? Un pod a-t-il redémarré ?* |
| **Source de données** | API FastAPI (PostgreSQL + Cassandra) | Endpoint `/metrics` FastAPI + `kube-state-metrics` |
| **Exemples d'indicateurs** | Nombre de véhicules critiques, carte Paris, météo, autonomie | Statut UP/DOWN, latence P95, erreurs 4xx/5xx, réplicas Cassandra Ready (`/3`), âge de la dernière ingestion ETL |

## Composants fournis

- `prometheus/prometheus.yml` : scrape l'API FastAPI (`/metrics`), Prometheus lui-même et `kube-state-metrics`.
- `grafana/provisioning/datasources/prometheus.yaml` : connexion automatique de Grafana à Prometheus.
- `grafana/provisioning/dashboards/dashboards.yaml` & `grafana/dashboards/urban-mobility-ops.json` : dashboard de supervision pré-chargé dès le démarrage.

## Accès sur la VM Linux (K3s)

- **Prometheus** : `http://<IP_VM>:30900` (onglet *Status → Targets* pour vérifier le scraping).
- **Grafana** : `http://<IP_VM>:30300` (identifiant `admin`, mot de passe défini dans le Secret Kubernetes `mobility-secrets` → dashboard *Supervision Technique / Urban Mobility — Supervision Technique*).
