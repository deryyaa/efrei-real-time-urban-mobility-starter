-- =============================================================================
-- EFREI M2 DE2 - Real-Time Urban Mobility Intelligence
-- Schéma Cassandra : Keyspace RF=1 (développement local mono-nœud uniquement)
-- =============================================================================
-- ATTENTION : Ce fichier sert uniquement aux essais locaux sur une machine
-- disposant d'un seul conteneur Cassandra.
-- Sur le cluster Kubernetes (3 nœuds), utiliser init_rf3.cql (RF=3).

CREATE KEYSPACE IF NOT EXISTS mobility
WITH replication = {
    'class': 'SimpleStrategy',
    'replication_factor': 1
}
AND durable_writes = true;

USE mobility;

CREATE TABLE IF NOT EXISTS fleet_kpi_history (
    city TEXT,
    snapshot_date DATE,
    snapshot_ts TIMESTAMP,
    run_id UUID,
    total_vehicles INT,
    available_vehicles INT,
    disabled_vehicles INT,
    reserved_vehicles INT,
    critical_battery_vehicles INT,
    low_battery_vehicles INT,
    ok_battery_vehicles INT,
    unknown_battery_vehicles INT,
    avg_battery_percent DOUBLE,
    avg_range_km DOUBLE,
    temperature_c DOUBLE,
    humidity_percent DOUBLE,
    precipitation_mm DOUBLE,
    wind_speed_kmh DOUBLE,
    PRIMARY KEY ((city, snapshot_date), snapshot_ts)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC)
  AND default_time_to_live = 7776000;

CREATE TABLE IF NOT EXISTS vehicle_snapshots_by_day (
    city TEXT,
    snapshot_date DATE,
    snapshot_ts TIMESTAMP,
    bike_id TEXT,
    run_id UUID,
    vehicle_type_id TEXT,
    lat DOUBLE,
    lon DOUBLE,
    battery_percent DOUBLE,
    battery_category TEXT,
    range_km DOUBLE,
    is_disabled BOOLEAN,
    is_reserved BOOLEAN,
    is_available BOOLEAN,
    last_reported TIMESTAMP,
    PRIMARY KEY ((city, snapshot_date), snapshot_ts, bike_id)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC, bike_id ASC)
  AND default_time_to_live = 2592000;

CREATE TABLE IF NOT EXISTS vehicle_history_by_bike (
    bike_id TEXT,
    snapshot_ts TIMESTAMP,
    run_id UUID,
    vehicle_type_id TEXT,
    lat DOUBLE,
    lon DOUBLE,
    battery_percent DOUBLE,
    battery_category TEXT,
    range_km DOUBLE,
    is_disabled BOOLEAN,
    is_reserved BOOLEAN,
    is_available BOOLEAN,
    PRIMARY KEY ((bike_id), snapshot_ts)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC)
  AND default_time_to_live = 2592000;

CREATE TABLE IF NOT EXISTS consistency_test_events (
    test_id TEXT,
    event_ts TIMESTAMP,
    scenario TEXT,
    consistency_level TEXT,
    payload TEXT,
    PRIMARY KEY ((test_id), event_ts)
) WITH CLUSTERING ORDER BY (event_ts DESC);
