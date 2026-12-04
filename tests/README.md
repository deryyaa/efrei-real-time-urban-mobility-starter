# Tests automatisés, couverture et Quality Gate SonarQube

## Exécution locale

```bash
pytest --cov --cov-report=term-missing --cov-report=xml:coverage.xml --junitxml=test-results.xml
```

## Périmètre testé

- `tests/test_dott_api.py` & `tests/test_weather_api.py` : clients externes Dott GBFS et Open-Meteo.
- `tests/test_etl_transform.py` : normalisation batterie (`%`), autonomie (`km`), catégorisation (`< 20 %`, `20–40 %`, `≥ 40 %`), déduplication, bornage géographique Paris, règle `is_available`, calcul KPI et nettoyage météo.
- `tests/test_etl_extract_and_pipeline.py` : retries/backoff, `PostgresLoader`, `CassandraLoader`, orchestration `run_once` (succès, partiel, échec, dry-run) et CLI.
- `tests/test_backend_api.py` & `tests/test_backend_repository.py` : tous les endpoints FastAPI, validation des filtres, gestion 400/404/503, health checks, fallback Cassandra ➔ PostgreSQL et exposition Prometheus `/metrics`.
- `tests/test_frontend.py` : client REST `MobilityApiClient` et utilitaires d'affichage/sécurité XSS du dashboard.

## Périmètre exclu de la couverture (justifié pour SonarQube)

Conformément à la section 5.4 du cahier des charges, seules les couches non unitaires suivantes sont exclues dans `.coveragerc` et `sonar-project.properties` :
- `frontend/app.py` : rendu déclaratif de l'interface Streamlit (nécessite le runtime serveur Streamlit). Toute la logique client HTTP et formatage métier a été extraite dans `frontend/api_client.py` et `frontend/utils.py` et est couverte par les tests.
- `starter/main.py` : script de démonstration initial du starter kit.
- `**/__init__.py` : fichiers marqueurs de packages vides.
