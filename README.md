# EFREI M2 DE2 — Real-Time Urban Mobility Intelligence

Plateforme complète Data & DevOps de collecte, traitement, stockage, visualisation et livraison automatisée CI/CD des données de mobilité urbaine à Paris (**Dott GBFS** + **Open-Meteo**).

## Architecture & Stack Technique

| Couche | Technologies | Emplacement |
|---|---|---|
| **Collecte & ETL** | Python 3.11, Pandas, Dott GBFS, Open-Meteo | [`data_pipeline/`](./data_pipeline/) |
| **Stockage** | PostgreSQL 16 (état courant) & Apache Cassandra 4.1 (`RF = 3`, historique) | [`database/`](./database/) |
| **API Backend** | FastAPI, Pydantic, `prometheus-client` (`/docs`, `/api/health`, `/metrics`) | [`backend/`](./backend/) |
| **Dashboard Métier** | Streamlit, Plotly, Folium (OpenStreetMap) | [`frontend/`](./frontend/) |
| **Tests & Qualité** | `pytest`, `pytest-cov` (**95 %** de couverture, seuil ≥ 80 %), SonarQube Quality Gate | [`tests/`](./tests/), [`sonar-project.properties`](./sonar-project.properties) |
| **Conteneurisation** | Docker (images non-root) & Docker Compose (app + CI) | [`docker/`](./docker/), [`docker-compose.yml`](./docker-compose.yml), [`docker-compose.ci.yml`](./docker-compose.ci.yml) |
| **Orchestration** | Kubernetes (K3s sur VM Linux), StatefulSet Cassandra 3 nœuds, CronJob ETL | [`k8s/`](./k8s/), [`scripts/`](./scripts/) |
| **Supervision** | Prometheus, `kube-state-metrics`, Grafana (dashboard pré-provisionné) | [`monitoring/`](./monitoring/) |
| **CI/CD** | Jenkins (pipeline déclaratif 8 étapes), Docker Hub, déploiement SSH | [`Jenkinsfile`](./Jenkinsfile) |

## Démarrage rapide (développement local avec Docker)

```powershell
# 1. Copier et compléter les variables locales (jamais committé)
Copy-Item .env.example .env

# 2. Lancer toute la plateforme (PostgreSQL + Cassandra + ETL + FastAPI + Streamlit)
docker compose up --build -d
```

Accès locaux :
- **Dashboard métier Streamlit** : http://localhost:8501
- **Swagger / OpenAPI FastAPI** : http://localhost:8000/docs
- **Healthcheck API** : http://localhost:8000/api/health
- **Métriques Prometheus** : http://localhost:8000/metrics

## Tests automatisés et couverture

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest --cov --cov-report=term-missing --cov-report=xml:coverage.xml --junitxml=test-results.xml
```

- **Résultat** : 76 tests passés, **95 % de couverture** (exigence ≥ 80 %).
- Exclusions justifiées documentées dans [`tests/README.md`](./tests/README.md).

## Images Docker Hub

- Backend FastAPI : https://hub.docker.com/r/deryakeskin/urban-mobility-backend
- Dashboard Streamlit : https://hub.docker.com/r/deryakeskin/urban-mobility-frontend
- Pipeline ETL : https://hub.docker.com/r/deryakeskin/urban-mobility-etl

## Déploiement Kubernetes (K3s), Cassandra RF=3 & CI/CD

Consultez la documentation technique dans [`docs/`](./docs/) :
- [Architecture technique, pipeline Jenkins, règles métier & sécurité](./docs/README.md)
- [Cassandra RF=3 : topologie et protocole des 5 scénarios ONE / QUORUM / ALL](./docs/cassandra_replication_and_consistency.md)
- [Manifests Kubernetes, mise à jour & rollback](./k8s/README.md)
- [Supervision technique Prometheus & Grafana](./monitoring/README.md)
