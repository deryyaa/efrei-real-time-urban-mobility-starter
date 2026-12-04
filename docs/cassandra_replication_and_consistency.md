# Apache Cassandra — Réplication (RF = 3) et Tests de Cohérence

## 1. Architecture du cluster déployé sur Kubernetes

- **Workload** : `StatefulSet` `cassandra` (`k8s/04-cassandra-statefulset.yaml`) avec **`replicas: 3`** (`cassandra-0`, `cassandra-1`, `cassandra-2`).
- **Découverte réseau** : Headless Service `cassandra-headless` (`clusterIP: None`) fournissant des DNS stables par pod (`cassandra-0.cassandra-headless.urban-mobility.svc.cluster.local`, etc.).
- **Stockage persistant** : `volumeClaimTemplates` allouant un `PersistentVolumeClaim` dédié de `2 Gi` à chaque nœud.
- **Keyspace** (`k8s/05-cassandra-init-job.yaml`) :

```sql
CREATE KEYSPACE IF NOT EXISTS mobility
WITH replication = {
    'class': 'NetworkTopologyStrategy',
    'datacenter1': 3
}
AND durable_writes = true;
```

## 2. Différence entre Facteur de Réplication (RF) et Niveau de Cohérence (CL)

- **Facteur de réplication (`RF = 3`)** : défini au niveau du **keyspace**. Il indique sur combien de nœuds distincts chaque partition est copiée. Avec 3 nœuds et `RF = 3`, **chaque nœud détient 100 % des données** (`nodetool getendpoints` renvoie les 3 IPs des 3 pods).
- **Niveau de cohérence (`Consistency Level`)** : défini **par requête** (lecture ou écriture). Il fixe le nombre de réplicas devant répondre avant que le coordinateur ne renvoie un succès au client :
  - **`ONE`** : 1 réplica requis. Haute disponibilité (tolère 2 pannes sur 3), cohérence éventuelle.
  - **`QUORUM`** : $\lfloor RF/2 \rfloor + 1 = 2$ réplicas requis. Compromis optimal : tolère 1 panne tout en garantissant une **cohérence forte** dès que $R + W > RF$ ($2 + 2 = 4 > 3$).
  - **`ALL`** : 3 réplicas requis. Cohérence maximale mais tolérance aux pannes nulle (1 seul nœud coupé bloque l'opération).

> **Rappel important** : les niveaux de cohérence garantissent la fraîcheur/visibilité des lectures vis-à-vis des réplicas, mais ne remplacent pas une stratégie applicative de gestion des conflits ou de synchronisation (ex. double écriture PostgreSQL / Cassandra gérée par le pipeline ETL).

---

## 3. Protocole d'exécution des 5 scénarios obligatoires

Lancer le script automatisé sur la VM Linux (K3s) et conserver la trace complète dans `cassandra_test_report.txt` :

```bash
chmod +x k8s/cassandra-tests/run_consistency_tests.sh
./k8s/cassandra-tests/run_consistency_tests.sh | tee cassandra_test_report.txt
```

## 4. Matrice de synthèse des 5 scénarios

| Scénario | État des nœuds | `ONE` (1 réplica) | `QUORUM` (2 réplicas) | `ALL` (3 réplicas) | Interprétation |
|---|---|---|---|---|---|
| **1. Cluster sain** | 3/3 `UN` (`cassandra-0`, `1`, `2`) | Écriture OK / Lecture OK | Écriture OK / Lecture OK | Écriture OK / Lecture OK | Tous les réplicas sont joignables : les trois niveaux réussissent. |
| **2. 1 nœud indisponible** | 2/3 `UN`, `cassandra-2` arrêté (`DN`) | Écriture OK / Lecture OK | Écriture OK / Lecture OK | **ÉCHEC (`Unavailable`)** | 2 réplicas suffisent pour `ONE` et `QUORUM` ; `ALL` exige 3 réplicas et échoue immédiatement. |
| **3. Retour du nœud** | `cassandra-2` redémarré ➔ 3/3 `UN` + `nodetool repair` | Lecture depuis `cassandra-2` OK | Lecture OK | Lecture OK | `cassandra-2` réintègre l'anneau et rattrape les écritures manquées pendant la panne (hinted handoff + repair). |
| **4. 2 nœuds indisponibles** | 1/3 `UN` (`cassandra-0` seul) | Écriture OK / Lecture OK | **ÉCHEC (`Unavailable`)** | **ÉCHEC (`Unavailable`)** | Seul `ONE` reste disponible ; le quorum (2) n'est plus atteint. |
| **5. Comparaison cohérence** | 3/3 `UN` (`W=ONE/R=ONE`, `W=QUORUM/R=QUORUM`, `W=ALL/R=ONE`) | Cohérence éventuelle ($1+1 \le 3$) | Cohérence forte ($2+2 > 3$) | Cohérence forte ($3+1 > 3$) | Dès que $R + W > RF$, toute lecture intercepte au moins un réplica contenant la dernière écriture confirmée. |

## 5. Journal d'exécution réel des 5 scénarios (cluster K3s — 3 nœuds, RF = 3)

Exécution réalisée le 4 décembre 2026 via `./k8s/cassandra-tests/run_consistency_tests.sh`.

### Topologie et vérification RF = 3

```text
Datacenter: datacenter1
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack
UN  10.42.0.29  1.09 MiB  16      100.0%            12738631-7a70-4c41-9f48-fcadc8cfffa7  rack1
UN  10.42.0.27  1.14 MiB  16      100.0%            500f59fe-d810-4e12-96e2-d68b366e8dfc  rack1
UN  10.42.0.28  1.11 MiB  16      100.0%            9c70eeab-a1ba-46f5-b6a6-23b1d7439244  rack1

CREATE KEYSPACE mobility WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': '3'} AND durable_writes = true;

# nodetool getendpoints mobility consistency_test_events efrei-rf3-test
10.42.0.27
10.42.0.29
10.42.0.28
```

### Scénario 1 — Cluster sain (3/3 `UN`)
- `INSERT` & `SELECT` en `ONE`, `QUORUM` et `ALL` : **tous réussis (code 0)**, 3 lignes lues (`write_ONE_3nodes`, `write_QUORUM_3nodes`, `write_ALL_3nodes`).

### Scénario 2 — 1 nœud indisponible (`cassandra-2` arrêté : 2 `UN`, 1 `DN`)
```text
DN  10.42.0.29  1.09 MiB  16      100.0%  ...
UN  10.42.0.27  2.04 MiB  16      100.0%  ...
UN  10.42.0.28  1.11 MiB  16      100.0%  ...
```
- `ONE` : **SUCCÈS** (`write_ONE_2nodes` écrite et lue).
- `QUORUM` : **SUCCÈS** (`write_QUORUM_2nodes` écrite et lue grâce aux 2 réplicas vivants).
- `ALL` : **ÉCHEC ATTENDU** sur écriture et lecture :
  ```text
  Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 2}')
  ```

### Scénario 3 — Retour de `cassandra-2` et convergence
- Réintégration du pod (`3/3 UN`) puis `nodetool repair mobility` terminé avec succès en **7 secondes** (`Repair completed successfully`).
- Lecture directe depuis `cassandra-2` en `CONSISTENCY ONE` : les **5 lignes** sont présentes, y compris `write_ONE_2nodes` et `write_QUORUM_2nodes` écrites pendant l'indisponibilité du nœud ➔ **convergence confirmée**.

### Scénario 4 — 2 nœuds indisponibles (1 `UN`, 2 `DN`)
```text
DN  10.42.0.46  2.18 MiB  16      100.0%  ...
UN  10.42.0.27  2.52 MiB  16      100.0%  ...
DN  10.42.0.28  2.47 MiB  16      100.0%  ...
```
- `ONE` : **SUCCÈS** (`write_ONE_1node` écrite et lue).
- `QUORUM` : **ÉCHEC ATTENDU** :
  ```text
  Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level QUORUM" info={\'consistency\': \'QUORUM\', \'required_replicas\': 2, \'alive_replicas\': 1}')
  ```
- `ALL` : **ÉCHEC ATTENDU** :
  ```text
  Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 1}')
  ```
- Restauration du StatefulSet à 3 réplicas : retour `3/3 UN` vérifié.

### Scénario 5 — Comparaison de cohérence (`3/3 UN`)
- `W=ONE` → `R=ONE` : `val_1` (cohérence éventuelle : $1 + 1 \le 3$).
- `W=QUORUM` → `R=QUORUM` : `val_2_strong_quorum` (cohérence forte : $2 + 2 = 4 > 3$).
- `W=ALL` → `R=ONE` : `val_3_all_replicas` (cohérence forte : $3 + 1 = 4 > 3$).
