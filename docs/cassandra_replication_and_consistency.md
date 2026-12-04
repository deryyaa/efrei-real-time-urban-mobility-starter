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

## 5. Journal d'exécution des scénarios

Les sorties détaillées de l'exécution du script `k8s/cassandra-tests/run_consistency_tests.sh` (`nodetool status`, `nodetool getendpoints`, résultats `ONE`/`QUORUM`/`ALL` par scénario et convergence après `nodetool repair`) sont consignées lors de la campagne de validation sur le cluster Kubernetes.
