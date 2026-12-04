# Documentation d'Architecture — Real-Time Urban Mobility Intelligence

## 1. Vue d'ensemble de l'architecture

```mermaid
flowchart LR
    subgraph Sources["Sources publiques"]
        Dott["Dott GBFS Paris"]
        Meteo["Open-Meteo Paris"]
    end

    subgraph CI["PC Hôte — Chaîne CI/CD"]
        GitHub["GitHub (fork / dev)"]
        Jenkins["Jenkins Pipeline (8 étapes)"]
        Sonar["SonarQube (Quality Gate ≥ 80 %)"]
        Hub["Docker Hub (images taguées)"]
    end

    subgraph K8S["VM Linux Ubuntu — Cluster Kubernetes (K3s)"]
        ETL["CronJob ETL (Python / Pandas)"]
        PG[("PostgreSQL 16\nÉtat courant & référentiels")]
        Cass[("Cassandra StatefulSet\n3 nœuds · RF = 3\nHistorique & snapshots")]
        API["Backend FastAPI\n(2 réplicas · /metrics)"]
        UI["Dashboard Métier\nStreamlit (NodePort 30851)"]
        Prom["Prometheus\n(NodePort 30900)"]
        Graf["Grafana Ops\n(NodePort 30300)"]
    end

    GitHub --> Jenkins
    Jenkins --> Sonar
    Jenkins --> Hub
    Jenkins -- "SSH + kubectl apply" --> K8S

    Dott --> ETL
    Meteo --> ETL
    ETL --> PG
    ETL --> Cass
    PG --> API
    Cass --> API
    API --> UI
    API -- "/metrics" --> Prom
    Prom --> Graf
```

## 2. Choix technologiques justifiés

| Domaine | Technologie retenue | Justification |
|---|---|---|
| **Collecte & ETL** | Python 3.11, Pandas, `requests` | Nettoyage vectorisé, normalisation simple, retries/backoff sur API publiques |
| **Stockage courant** | PostgreSQL 16 | Contraintes d'intégrité, transactions ACID, filtres multi-critères rapides pour l'API et la carte |
| **Stockage historique** | Apache Cassandra 4.1 (3 nœuds, RF=3) | Écritures horodatées distribuées, TTL natif, tolérance aux pannes démontrable (`ONE`/`QUORUM`/`ALL`) |
| **Backend API** | FastAPI + Pydantic + `prometheus-client` | Documentation OpenAPI/Swagger native, performances async, instrumentation Prometheus intégrée |
| **Dashboard métier** | Streamlit + Plotly + Folium (OpenStreetMap) | Stack 100 % Python cohérente, carte interactive sans clé API, graphiques interactifs et thème moderne |
| **Qualité & CI/CD** | `pytest-cov`, SonarQube, Jenkins | Couverture mesurée (> 90 % pour seuil 80 %), Quality Gate bloquant, livraison automatisée |
| **Orchestration** | Kubernetes (K3s sur VM Linux Ubuntu) | Distribution Kubernetes légère et conforme production (Deployments, StatefulSets, CronJob, PVC, Secrets) |
| **Supervision** | Prometheus + `kube-state-metrics` + Grafana | Surveillance de l'API, de PostgreSQL, des 3 réplicas Cassandra et de la fraîcheur ETL |

## 3. Règles métier & qualité des données

- **Normalisation batterie** : `current_fuel_percent * 100` si dans `[0, 1]`, conservé si dans `]1, 100]`, sinon `NULL`.
- **Classification batterie** : `< 20 %` ➔ `critical` (rouge) ; `20 % à < 40 %` ➔ `low` (orange) ; `≥ 40 %` ➔ `ok` (vert) ; manquant ➔ `unknown` (gris).
- **Normalisation autonomie** : `current_range_meters / 1000` (en km, `≥ 0`).
- **Disponibilité estimée** : `is_available = (NOT is_disabled) AND (NOT is_reserved)`. Il s'agit d'un indicateur opérationnel dérivé du flux GBFS et non d'une garantie commerciale.
- **Validation géographique & déduplication** : filtrage dans la bounding box Île-de-France (`lat ∈ [48.5, 49.2]`, `lon ∈ [1.8, 2.9]`) et déduplication par `bike_id` en conservant le `last_reported` le plus récent.

## 4. Sécurité et gestion des secrets

- Aucun mot de passe, clé privée, token ou fichier `.env` réel n'est committé dans Git (`.gitignore` et `.dockerignore` dédiés).
- Les images Docker s'exécutent avec un utilisateur **non-root** (`appuser`).
- Les secrets Kubernetes (`mobility-secrets`) sont créés hors Git via `kubectl create secret`.
- Les credentials Jenkins (`dockerhub-credentials`, `sonarqube-token`, `vm-ssh-key`) sont gérés dans le coffre chiffré de Jenkins et masqués dans les logs.

## 5. Chaîne CI/CD Jenkins & Credentials requis

Le pipeline déclaratif (`Jenkinsfile`) exécute 8 étapes séquentielles sur la branche `dev` :
1. **Checkout** : récupération du dépôt et génération du tag traçable `<BUILD_NUMBER>-<GIT_COMMIT_SHORT>`.
2. **Préparation** : création d'un environnement virtuel Python isolé et installation des dépendances.
3. **Tests & Couverture** : exécution de `pytest` avec couverture (`--cov-fail-under=80`) et génération de `coverage.xml` et `test-results.xml`.
4. **Analyse SonarQube & Quality Gate** : exécution de `sonar-scanner` et vérification bloquante du Quality Gate (`status == OK`).
5. **Build Docker** : construction des 3 images (`urban-mobility-backend`, `urban-mobility-frontend`, `urban-mobility-etl`).
6. **Publication Docker Hub** : authentification sécurisée et publication des images versionnées.
7. **Déploiement Kubernetes** : transfert SSH des manifests et exécution de `scripts/deploy_k8s.sh` sur le cluster K3s.
8. **Vérification post-déploiement** : contrôle des pods, services, PVC, StatefulSet Cassandra et endpoints `/api/health`, `/_stcore/health`, `/-/ready`.

Credentials à déclarer dans Jenkins (aucune valeur en clair dans le dépôt) :
- `dockerhub-credentials` *(Username with password)* : compte et Personal Access Token Docker Hub.
- `sonarqube-token` *(Secret text)* : token d'analyse SonarQube.
- `vm-ssh-key` *(SSH Username with private key)* : clé privée SSH d'accès au serveur Kubernetes.

## 6. Documents complémentaires

- [Réplication Cassandra RF=3 & Protocole des 5 scénarios ONE/QUORUM/ALL](./cassandra_replication_and_consistency.md)
- [Déploiement Kubernetes, mise à jour & rollback](../k8s/README.md)
- [Supervision technique Prometheus & Grafana](../monitoring/README.md)
