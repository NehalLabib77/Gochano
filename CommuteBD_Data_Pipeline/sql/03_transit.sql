-- ============================================================================
-- CommuteBD Data Pipeline — Step 3
-- transit.* — stops + routes per mode (bus / metro / railway / water / hub)
-- ============================================================================

-- ---------------------------------------------------------------------------
-- transit.stops — single canonical "transport point" table.
-- One row per physical stop / station / terminal regardless of mode.
-- Mode-specific details live in the per-mode tables below.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.stops (
    stop_id         bigserial PRIMARY KEY,
    external_id     text,                                  -- source's own id
    source_id       text REFERENCES fare.source_registry(source_id),
    name            text NOT NULL,
    name_bn         text,
    name_normalized text NOT NULL,
    mode            text NOT NULL CHECK (mode IN ('bus','metro','rail','launch','ferry','terminal','multimodal')),
    place_id        bigint REFERENCES geo.places(place_id) ON DELETE SET NULL,
    latitude        double precision,
    longitude       double precision,
    geom            geometry(Point, 4326),
    verified        boolean NOT NULL DEFAULT FALSE,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.000
                    CHECK (confidence >= 0 AND confidence <= 1),
    is_active       boolean NOT NULL DEFAULT TRUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, external_id, mode)
);
CREATE INDEX IF NOT EXISTS idx_stops_name_trgm   ON transit.stops USING GIN(name_normalized gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_stops_mode        ON transit.stops(mode);
CREATE INDEX IF NOT EXISTS idx_stops_place       ON transit.stops(place_id);
CREATE INDEX IF NOT EXISTS idx_stops_geom        ON transit.stops USING GIST(geom);
CREATE INDEX IF NOT EXISTS idx_stops_confidence  ON transit.stops(confidence);

CREATE OR REPLACE FUNCTION transit.normalize_stop_name() RETURNS trigger AS $$
BEGIN
    NEW.name_normalized := lower(regexp_replace(coalesce(NEW.name,''), '[^[:alnum:][:space:]]', '', 'g'));
    NEW.name_normalized := regexp_replace(NEW.name_normalized, '\s+', ' ', 'g');
    NEW.name_normalized := trim(NEW.name_normalized);
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_stops_normalize ON transit.stops;
CREATE TRIGGER trg_stops_normalize
    BEFORE INSERT OR UPDATE OF name ON transit.stops
    FOR EACH ROW EXECUTE FUNCTION transit.normalize_stop_name();

-- ---------------------------------------------------------------------------
-- transit.routes — one row per route (bus line, metro line, railway line, …)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.routes (
    route_id        bigserial PRIMARY KEY,
    external_id     text NOT NULL,                -- e.g. BRTA_A_101_NO, MRT6
    source_id       text REFERENCES fare.source_registry(source_id),
    mode            text NOT NULL CHECK (mode IN ('bus','metro','rail','launch','ferry')),
    operator_name   text,                         -- BRTA / Achim Paribahan / DMTCL / Bangladesh Railway
    operator_name_bn text,
    route_code      text,
    route_name      text,
    route_name_bn   text,
    origin_name     text,
    destination_name text,
    total_distance_km numeric(10,3),
    stop_count      integer,
    fare_per_km_tk  numeric(10,3),
    minimum_fare_tk numeric(10,2),
    max_fare_tk     numeric(10,2),
    is_active       boolean NOT NULL DEFAULT TRUE,
    live_use        boolean NOT NULL DEFAULT TRUE,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.000,
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, external_id, mode)
);
CREATE INDEX IF NOT EXISTS idx_routes_mode          ON transit.routes(mode);
CREATE INDEX IF NOT EXISTS idx_routes_operator      ON transit.routes(operator_name);
CREATE INDEX IF NOT EXISTS idx_routes_confidence    ON transit.routes(confidence);
CREATE INDEX IF NOT EXISTS idx_routes_external_id   ON transit.routes(external_id);

-- ---------------------------------------------------------------------------
-- transit.route_stops — ordered stop list per route.
-- Replaces both brta_route_stops and bus_service_stops.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.route_stops (
    route_id        bigint NOT NULL REFERENCES transit.routes(route_id) ON DELETE CASCADE,
    stop_sequence   integer NOT NULL CHECK (stop_sequence > 0),
    stop_id         bigint NOT NULL REFERENCES transit.stops(stop_id) ON DELETE RESTRICT,
    stop_name_snapshot text NOT NULL,             -- freezes historical name
    cumulative_distance_km numeric(10,3),
    segment_distance_km   numeric(10,3),
    boarding_allowed      boolean NOT NULL DEFAULT TRUE,
    alighting_allowed     boolean NOT NULL DEFAULT TRUE,
    source_id       text REFERENCES fare.source_registry(source_id),
    confidence      numeric(4,3) NOT NULL DEFAULT 0.000,
    PRIMARY KEY (route_id, stop_sequence)
);
CREATE INDEX IF NOT EXISTS idx_route_stops_stop    ON transit.route_stops(stop_id);
CREATE INDEX IF NOT EXISTS idx_route_stops_route   ON transit.route_stops(route_id);

-- ---------------------------------------------------------------------------
-- transit.metro_edges — directed metro station edges (line segments).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.metro_edges (
    edge_id         bigserial PRIMARY KEY,
    line_id         text NOT NULL,
    from_station_id bigint NOT NULL REFERENCES transit.stops(stop_id),
    to_station_id   bigint NOT NULL REFERENCES transit.stops(stop_id),
    distance_km     numeric(10,3),
    duration_min    numeric(6,2),
    source_id       text REFERENCES fare.source_registry(source_id),
    confidence      numeric(4,3) NOT NULL DEFAULT 0.950
);
CREATE INDEX IF NOT EXISTS idx_metro_edges_line ON transit.metro_edges(line_id);

-- ---------------------------------------------------------------------------
-- transit.railway — railway station metadata not covered by stops table.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.railway_stations (
    station_id      bigint PRIMARY KEY REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
    station_code    text,
    zone            text,
    has_booking_office boolean,
    source_id       text REFERENCES fare.source_registry(source_id)
);

CREATE TABLE IF NOT EXISTS transit.railway_routes (
    route_id        bigint PRIMARY KEY REFERENCES transit.routes(route_id) ON DELETE CASCADE,
    train_class     text,                 -- intercity, mail, commuter, express, …
    frequency       text,
    journey_hours   numeric(5,2),
    source_id       text REFERENCES fare.source_registry(source_id)
);

-- ---------------------------------------------------------------------------
-- transit.water — launch/ferry terminals and routes.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.water_terminals (
    terminal_id     bigint PRIMARY KEY REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
    terminal_kind   text CHECK (terminal_kind IN ('launch','ferry','speedboat','other')),
    has_pier        boolean NOT NULL DEFAULT TRUE,
    source_id       text REFERENCES fare.source_registry(source_id)
);

CREATE TABLE IF NOT EXISTS transit.water_routes (
    route_id        bigint PRIMARY KEY REFERENCES transit.routes(route_id) ON DELETE CASCADE,
    vessel_kind     text,
    season          text,
    journey_hours   numeric(5,2),
    source_id       text REFERENCES fare.source_registry(source_id)
);

-- ---------------------------------------------------------------------------
-- transit.bus_companies — operators normalised from bus_services.csv
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.bus_companies (
    company_id      bigserial PRIMARY KEY,
    external_id     text NOT NULL,
    operator_name   text NOT NULL,
    operator_name_bn text,
    service_type    text,
    current_status  text,
    image_url       text,
    source_id       text REFERENCES fare.source_registry(source_id),
    UNIQUE (source_id, external_id)
);
CREATE INDEX IF NOT EXISTS idx_bus_companies_name ON transit.bus_companies(operator_name);

-- ---------------------------------------------------------------------------
-- transit.bus_routes — alias of routes(mode='bus') with company linkage.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transit.bus_routes (
    bus_route_id    bigserial PRIMARY KEY,
    company_id      bigint REFERENCES transit.bus_companies(company_id) ON DELETE SET NULL,
    route_id        bigint NOT NULL REFERENCES transit.routes(route_id) ON DELETE CASCADE,
    start_stop_raw  text,
    end_stop_raw    text,
    time_text       text,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.500,
    verified        boolean NOT NULL DEFAULT FALSE,
    source_id       text REFERENCES fare.source_registry(source_id),
    UNIQUE (company_id, route_id)
);
CREATE INDEX IF NOT EXISTS idx_bus_routes_company ON transit.bus_routes(company_id);

-- ---------------------------------------------------------------------------
-- Staging mirrors (loaded before validation, then promoted to canonical
-- tables by `scripts/etl_promote.py`).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staging.places_raw         (LIKE geo.places INCLUDING ALL);
CREATE TABLE IF NOT EXISTS staging.stops_raw          (LIKE transit.stops INCLUDING ALL);
CREATE TABLE IF NOT EXISTS staging.routes_raw         (LIKE transit.routes INCLUDING ALL);
CREATE TABLE IF NOT EXISTS staging.route_stops_raw   (LIKE transit.route_stops INCLUDING ALL);
