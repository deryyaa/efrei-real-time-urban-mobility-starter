# Pipeline ETL — Collecte, Transformation et Chargement

Ce module orchestre la collecte périodique des données **Dott GBFS Paris** et **Open-Meteo**, leur nettoyage/normalisation avec **Pandas**, puis leur persistance dans **PostgreSQL** et **Apache Cassandra**.

## Architecture interne

| Fichier | Responsabilité |
|---|---|
| `config.py` | Chargement typé de la configuration via variables d'environnement (`.env` hors Git) |
| `extract.py` | Appels API Dott GBFS et Open-Meteo avec retries, backoff et gestion des erreurs réseau |
| `transform.py` | Validation des coordonnées (zone Île-de-France), déduplication par `bike_id`, normalisation batterie (`%`) et autonomie (`km`), calcul de `is_available` et des KPI |
| `load.py` | Persistance transactionnelle PostgreSQL (`PostgresLoader`) et historisation concurrente Cassandra (`CassandraLoader`) |
| `pipeline.py` | Orchestration (`run_once`, `run_loop`) et interface CLI (`--once`, `--loop`, `--dry-run`) |

## Règles de transformation documentées

- **Batterie (`battery_percent`)** : `current_fuel_percent * 100` si dans `[0, 1]`, conservé si dans `]1, 100]`, `None` si hors bornes ou invalide.
- **Catégorie batterie (`battery_category`)** :
  - `< 20 %` ➔ `critical` (rouge)
  - `[20 %, 40 %[` ➔ `low` (orange)
  - `≥ 40 %` ➔ `ok` (vert)
  - manquant ➔ `unknown`
- **Autonomie (`range_km`)** : `current_range_meters / 1000`, arrondi à 2 décimales (`None` si `< 0` ou invalide).
- **Disponibilité (`is_available`)** : `(not is_disabled) and (not is_reserved)` — indicateur opérationnel estimé, non contractuel.
- **Déduplication** : en cas de doublon de `bike_id`, l'enregistrement ayant le `last_reported` le plus récent est conservé.

## Exécution

```bash
# Test à blanc sans base de données (collecte réelle + transformation + KPI)
python -m data_pipeline.pipeline --once --dry-run

# Exécution unique vers PostgreSQL + Cassandra (ex. Kubernetes CronJob)
python -m data_pipeline.pipeline --once

# Exécution périodique toutes les 5 minutes
python -m data_pipeline.pipeline --loop --interval 300
```
