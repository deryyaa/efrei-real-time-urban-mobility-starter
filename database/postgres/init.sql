-- =============================================================================
-- EFREI M2 DE2 - Real-Time Urban Mobility Intelligence
-- Schéma PostgreSQL : données courantes, référentiels et métadonnées d'ingestion
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. Journal des exécutions du pipeline ETL
CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id UUID PRIMARY KEY,
    snapshot_ts TIMESTAMPTZ NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
    vehicles_fetched INTEGER NOT NULL DEFAULT 0 CHECK (vehicles_fetched >= 0),
    vehicles_valid INTEGER NOT NULL DEFAULT 0 CHECK (vehicles_valid >= 0),
    vehicles_rejected INTEGER NOT NULL DEFAULT 0 CHECK (vehicles_rejected >= 0),
    weather_fetched BOOLEAN NOT NULL DEFAULT FALSE,
    error_message TEXT,
    duration_ms INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ingestion_runs_snapshot_ts
    ON ingestion_runs (snapshot_ts DESC);

-- 2. Référentiel des types de véhicules observés dans le flux Dott GBFS
CREATE TABLE IF NOT EXISTS vehicle_types (
    vehicle_type_id VARCHAR(64) PRIMARY KEY,
    label VARCHAR(128) NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. État courant de la flotte (dernier état connu de chaque véhicule)
-- Règle métier documentée :
--   is_available = (NOT is_disabled) AND (NOT is_reserved)
--   Il s'agit d'une estimation opérationnelle basée sur les indicateurs GBFS,
--   et non d'une garantie de disponibilité commerciale.
CREATE TABLE IF NOT EXISTS vehicles_current (
    bike_id VARCHAR(128) PRIMARY KEY,
    vehicle_type_id VARCHAR(64) NOT NULL REFERENCES vehicle_types(vehicle_type_id),
    lat DOUBLE PRECISION NOT NULL CHECK (lat BETWEEN -90.0 AND 90.0),
    lon DOUBLE PRECISION NOT NULL CHECK (lon BETWEEN -180.0 AND 180.0),
    battery_percent DOUBLE PRECISION CHECK (battery_percent IS NULL OR (battery_percent >= 0.0 AND battery_percent <= 100.0)),
    battery_category VARCHAR(16) NOT NULL CHECK (battery_category IN ('critical', 'low', 'ok', 'unknown')),
    range_km DOUBLE PRECISION CHECK (range_km IS NULL OR range_km >= 0.0),
    is_disabled BOOLEAN NOT NULL DEFAULT FALSE,
    is_reserved BOOLEAN NOT NULL DEFAULT FALSE,
    is_available BOOLEAN NOT NULL,
    last_reported TIMESTAMPTZ,
    snapshot_ts TIMESTAMPTZ NOT NULL,
    run_id UUID NOT NULL REFERENCES ingestion_runs(run_id) ON DELETE CASCADE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_vehicles_current_battery
    ON vehicles_current (battery_percent);

CREATE INDEX IF NOT EXISTS idx_vehicles_current_category
    ON vehicles_current (battery_category);

CREATE INDEX IF NOT EXISTS idx_vehicles_current_available
    ON vehicles_current (is_available);

CREATE INDEX IF NOT EXISTS idx_vehicles_current_type
    ON vehicles_current (vehicle_type_id);

CREATE INDEX IF NOT EXISTS idx_vehicles_current_snapshot_ts
    ON vehicles_current (snapshot_ts DESC);

-- 4. Relevés météorologiques de Paris (Open-Meteo)
CREATE TABLE IF NOT EXISTS weather_observations (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES ingestion_runs(run_id) ON DELETE CASCADE,
    snapshot_ts TIMESTAMPTZ NOT NULL,
    observed_at TIMESTAMPTZ,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    temperature_c DOUBLE PRECISION,
    humidity_percent DOUBLE PRECISION CHECK (humidity_percent IS NULL OR (humidity_percent >= 0.0 AND humidity_percent <= 100.0)),
    precipitation_mm DOUBLE PRECISION CHECK (precipitation_mm IS NULL OR precipitation_mm >= 0.0),
    wind_speed_kmh DOUBLE PRECISION CHECK (wind_speed_kmh IS NULL OR wind_speed_kmh >= 0.0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_weather_observations_snapshot_ts
    ON weather_observations (snapshot_ts DESC);

-- 5. Agrégats KPI par snapshot (accès relationnel rapide et secours si Cassandra est indisponible)
CREATE TABLE IF NOT EXISTS fleet_kpi_snapshots (
    run_id UUID PRIMARY KEY REFERENCES ingestion_runs(run_id) ON DELETE CASCADE,
    snapshot_ts TIMESTAMPTZ NOT NULL,
    total_vehicles INTEGER NOT NULL DEFAULT 0,
    available_vehicles INTEGER NOT NULL DEFAULT 0,
    disabled_vehicles INTEGER NOT NULL DEFAULT 0,
    reserved_vehicles INTEGER NOT NULL DEFAULT 0,
    critical_battery_vehicles INTEGER NOT NULL DEFAULT 0,
    low_battery_vehicles INTEGER NOT NULL DEFAULT 0,
    ok_battery_vehicles INTEGER NOT NULL DEFAULT 0,
    unknown_battery_vehicles INTEGER NOT NULL DEFAULT 0,
    avg_battery_percent DOUBLE PRECISION,
    avg_range_km DOUBLE PRECISION
);

CREATE INDEX IF NOT EXISTS idx_fleet_kpi_snapshots_ts
    ON fleet_kpi_snapshots (snapshot_ts DESC);
