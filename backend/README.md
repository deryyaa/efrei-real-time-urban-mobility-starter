# Backend — API REST FastAPI

API REST documentée automatiquement via OpenAPI/Swagger (`/docs`), lisant l'état courant depuis **PostgreSQL** et les séries temporelles historiques depuis **Apache Cassandra** (avec repli automatique sur PostgreSQL en cas d'indisponibilité temporaire de Cassandra).

## Endpoints principaux

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/api/live` | Probe de vivacité Kubernetes (`livenessProbe`) |
| `GET` | `/api/health` | Probe de disponibilité (`readinessProbe`) : vérifie PostgreSQL, Cassandra et la dernière ingestion |
| `GET` | `/api/kpis` | KPI globaux de la flotte + conditions météo Paris + date de dernière ingestion |
| `GET` | `/api/vehicles` | Liste filtrable (`min_battery`, `max_battery`, `battery_category`, `min_range_km`, `max_range_km`, `available_only`, `is_disabled`, `is_reserved`, `vehicle_type`, `limit`, `offset`) |
| `GET` | `/api/vehicles/critical` | Raccourci métier : tous les véhicules avec batterie critique (`< 20 %`) |
| `GET` | `/api/vehicles/{bike_id}` | Fiche détaillée d'un véhicule |
| `GET` | `/api/vehicle-types` | Liste des types de véhicules observés |
| `GET` | `/api/weather/current` | Dernier relevé météo Open-Meteo à Paris |
| `GET` | `/api/stats/distributions` | Données agrégées pour les graphiques (catégories batterie, histogrammes batterie & autonomie, statuts, types) |
| `GET` | `/api/history?hours=24` | Évolution historique des KPI et de la météo (source primaire : Cassandra) |
| `GET` | `/metrics` | Métriques techniques & métier au format Prometheus |

## Lancement local

```bash
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Documentation interactive : `http://localhost:8000/docs`
