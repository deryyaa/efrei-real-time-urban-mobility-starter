# Architecture de stockage — PostgreSQL & Apache Cassandra

La plateforme combine deux moteurs complémentaires, alimentés explicitement par le pipeline ETL (`data_pipeline/`). Il ne s'agit pas d'une réplication native entre PostgreSQL et Cassandra : chaque base répond à un besoin analytique et opérationnel distinct.

## 1. Répartition des rôles

| Base de données | Rôle | Données stockées | Points forts exploités |
|---|---|---|---|
| **PostgreSQL** (`postgres/init.sql`) | État courant, référentiels, filtres combinés et journalisation ETL | `ingestion_runs`, `vehicle_types`, `vehicles_current`, `weather_observations`, `fleet_kpi_snapshots` | Contraintes d'intégrité (PK/FK/CHECK), requêtes multi-filtres ad-hoc (batterie, autonomie, type, disponibilité), transactions ACID |
| **Apache Cassandra** (`cassandra/init_rf3.cql`) | Historisation des snapshots et séries temporelles haute disponibilité | `fleet_kpi_history`, `vehicle_snapshots_by_day`, `vehicle_history_by_bike`, `consistency_test_events` | Écritures massives distribuées, tolérance aux pannes (RF=3), TTL natif, lecture séquentielle rapide par plage de dates |

## 2. Stratégie d'alimentation (Double écriture maîtrisée)

À chaque exécution du pipeline ETL (horodatage unique `snapshot_ts` et identifiant `run_id`) :

1. **PostgreSQL (transaction atomique)** :
   - Insertion d'une entrée dans `ingestion_runs`.
   - Upsert des types de véhicules dans `vehicle_types`.
   - Remplacement/mise à jour atomique de `vehicles_current` pour refléter exactement le dernier snapshot valide.
   - Insertion du relevé météo dans `weather_observations` et des indicateurs agrégés dans `fleet_kpi_snapshots`.
2. **Cassandra (append-only horodaté)** :
   - Insertion de la ligne agrégée + météo dans `fleet_kpi_history`.
   - Insertion en lot (batch/async) des véhicules dans `vehicle_snapshots_by_day` et `vehicle_history_by_bike` (avec TTL de 30 jours).
   - En cas d'indisponibilité temporaire de Cassandra, l'ingestion PostgreSQL reste valide et le statut du run est enregistré comme `partial` afin de ne pas bloquer la vue temps réel.

## 3. Modélisation Cassandra — Clés de partition et clustering

- **`fleet_kpi_history`** — `PRIMARY KEY ((city, snapshot_date), snapshot_ts)` :
  - **Partition key** `(city, snapshot_date)` : partitionnement journalier (bucket) qui borne la taille de chaque partition et évite les *wide partitions* infinies.
  - **Clustering key** `snapshot_ts DESC` : trie les relevés du plus récent au plus ancien dans la partition.
- **`vehicle_snapshots_by_day`** — `PRIMARY KEY ((city, snapshot_date), snapshot_ts, bike_id)` :
  - Permet d'interroger les snapshots d'une journée donnée et de filtrer par plage d'horodatages.
- **`vehicle_history_by_bike`** — `PRIMARY KEY ((bike_id), snapshot_ts)` :
  - Permet de retracer l'historique d'un véhicule particulier (`bike_id`) sans scanner toute la flotte.
- **`consistency_test_events`** — `PRIMARY KEY ((test_id), event_ts)` :
  - Isole les scénarios de test `ONE` / `QUORUM` / `ALL` des données métier.

## 4. Réplication (RF) vs Niveau de cohérence (Consistency Level)

- **Facteur de réplication (`RF = 3`)** : propriété du **keyspace** indiquant sur combien de nœuds distincts chaque donnée est dupliquée (`NetworkTopologyStrategy`, `datacenter1: 3` sur le StatefulSet Kubernetes de 3 nœuds).
- **Niveau de cohérence (`ONE`, `QUORUM`, `ALL`)** : paramètre **par requête** (lecture ou écriture) indiquant combien de réplicas doivent confirmer l'opération avant de répondre au client :
  - `ONE` : 1 réplica requis (tolère 2 nœuds en panne sur 3).
  - `QUORUM` : $\lfloor RF/2 \rfloor + 1 = 2$ réplicas requis (tolère 1 nœud en panne ; garantit la cohérence forte si $R + W > RF$, ici $2 + 2 = 4 > 3$).
  - `ALL` : 3 réplicas requis (aucune tolérance aux pannes).
