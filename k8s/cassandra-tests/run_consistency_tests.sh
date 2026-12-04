#!/usr/bin/env bash
# =============================================================================
# Protocole automatisé des 5 scénarios Cassandra (RF = 3 : ONE / QUORUM / ALL)
# Conforme à la section 5.8 du cahier des charges EFREI M2 DE2.
#
# Utilisation sur la VM Linux (K3s) :
#   chmod +x k8s/cassandra-tests/run_consistency_tests.sh
#   ./k8s/cassandra-tests/run_consistency_tests.sh | tee cassandra_test_report.txt
# =============================================================================
set -u

NS="urban-mobility"
POD="cassandra-0"
TEST_KEY="efrei-rf3-test"

banner() {
  echo ""
  echo "============================================================================="
  echo "  $1"
  echo "============================================================================="
}

run_cql() {
  local level="$1"
  local cql="$2"
  echo ">>> [CONSISTENCY ${level}] ${cql}"
  kubectl exec -n "${NS}" "${POD}" -- cqlsh -e "CONSISTENCY ${level}; USE mobility; ${cql}" 2>&1
  local rc=$?
  if [ $rc -eq 0 ]; then
    echo "    -> RESULTAT : SUCCES (code 0)"
  else
    echo "    -> RESULTAT : ECHEC ATTENDU/OBSERVE (code ${rc})"
  fi
}

show_cluster_state() {
  echo "--- Etat du cluster (nodetool status) ---"
  kubectl exec -n "${NS}" "${POD}" -- nodetool status
}

banner "0. VERIFICATION TOPOLOGIE & REPLICATION (RF = 3)"
show_cluster_state
echo "--- Verification du Keyspace mobility ---"
kubectl exec -n "${NS}" "${POD}" -- cqlsh -e "DESCRIBE KEYSPACE mobility;"
echo "--- Repartition des replicas pour la cle '${TEST_KEY}' ---"
kubectl exec -n "${NS}" "${POD}" -- nodetool getendpoints mobility consistency_test_events "${TEST_KEY}"

banner "SCENARIO 1 — CLUSTER SAIN (3/3 noeuds UN)"
for CL in ONE QUORUM ALL; do
  run_cql "${CL}" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}', toTimestamp(now()), 'scenario1_healthy', '${CL}', 'write_${CL}_3nodes');"
  run_cql "${CL}" "SELECT scenario, consistency_level, payload FROM consistency_test_events WHERE test_id='${TEST_KEY}' LIMIT 3;"
done

banner "SCENARIO 2 — 1 NOEUD INDISPONIBLE (arret temporaire de cassandra-2)"
echo "Isolation/arret de cassandra-2 via mise a l'echelle du StatefulSet a 2 replicas..."
kubectl scale statefulset cassandra -n "${NS}" --replicas=2
echo "Attente de la detection DN (Down/Normal) par le gossip (~25s)..."
sleep 25
show_cluster_state
for CL in ONE QUORUM ALL; do
  run_cql "${CL}" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}', toTimestamp(now()), 'scenario2_1node_down', '${CL}', 'write_${CL}_2nodes');"
  run_cql "${CL}" "SELECT scenario, consistency_level, payload FROM consistency_test_events WHERE test_id='${TEST_KEY}' LIMIT 3;"
done

banner "SCENARIO 3 — RETOUR DU NOEUD (reintegration de cassandra-2 + convergence)"
kubectl scale statefulset cassandra -n "${NS}" --replicas=3
echo "Attente du retour Ready de cassandra-2..."
kubectl rollout status statefulset/cassandra -n "${NS}" --timeout=300s
sleep 15
show_cluster_state
echo "Execution de nodetool repair sur le keyspace mobility..."
kubectl exec -n "${NS}" "${POD}" -- nodetool repair mobility
echo "Verification de la convergence en lisant directement depuis cassandra-2 (CONSISTENCY ONE) :"
kubectl exec -n "${NS}" cassandra-2 -- cqlsh -e "CONSISTENCY ONE; USE mobility; SELECT scenario, consistency_level, payload FROM consistency_test_events WHERE test_id='${TEST_KEY}' LIMIT 10;"

banner "SCENARIO 4 — 2 NOEUDS INDISPONIBLES (1/3 replica disponible)"
kubectl scale statefulset cassandra -n "${NS}" --replicas=1
echo "Attente de la detection DN pour cassandra-1 et cassandra-2 (~25s)..."
sleep 25
show_cluster_state
for CL in ONE QUORUM ALL; do
  run_cql "${CL}" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}', toTimestamp(now()), 'scenario4_2nodes_down', '${CL}', 'write_${CL}_1node');"
  run_cql "${CL}" "SELECT scenario, consistency_level, payload FROM consistency_test_events WHERE test_id='${TEST_KEY}' LIMIT 3;"
done

echo "Restauration du cluster a 3 noeuds..."
kubectl scale statefulset cassandra -n "${NS}" --replicas=3
kubectl rollout status statefulset/cassandra -n "${NS}" --timeout=300s
sleep 15
show_cluster_state

banner "SCENARIO 5 — COMPARAISON COHERENCE (W=ONE/R=ONE vs W=QUORUM/R=QUORUM vs W=ALL/R=ONE)"
run_cql "ONE" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}_s5', toTimestamp(now()), 'scenario5', 'W_ONE', 'val_1');"
run_cql "ONE" "SELECT payload FROM consistency_test_events WHERE test_id='${TEST_KEY}_s5' LIMIT 1;"

run_cql "QUORUM" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}_s5', toTimestamp(now()), 'scenario5', 'W_QUORUM', 'val_2_strong_quorum');"
run_cql "QUORUM" "SELECT payload FROM consistency_test_events WHERE test_id='${TEST_KEY}_s5' LIMIT 1;"

run_cql "ALL" "INSERT INTO consistency_test_events (test_id, event_ts, scenario, consistency_level, payload) VALUES ('${TEST_KEY}_s5', toTimestamp(now()), 'scenario5', 'W_ALL', 'val_3_all_replicas');"
run_cql "ONE" "SELECT payload FROM consistency_test_events WHERE test_id='${TEST_KEY}_s5' LIMIT 1;"

banner "FIN DES 5 SCENARIOS — CLUSTER RESTAURE A 3 NOEUDS"
