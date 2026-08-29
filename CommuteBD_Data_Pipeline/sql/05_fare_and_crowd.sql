-- ============================================================================
-- CommuteBD Data Pipeline — Step 5
-- fare.* + crowd.* — fare rules, fare history, crowd reports
-- ============================================================================

-- ---------------------------------------------------------------------------
-- fare.rules — one row per published rule (mode + coverage).
-- Replaces legacy fare_rules.csv.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fare.rules (
    rule_id              text PRIMARY KEY,           -- e.g. RULE_BUS_DHAKA_METRO
    mode                 text NOT NULL,
    coverage             text,
    effective_from       date,
    base_or_minimum_tk   numeric(10,2),
    included_distance_km numeric(10,3),
    per_km_tk            numeric(10,3),
    waiting_rule         text,
    other_rule           text,
    production_status    text,
    source_id            text REFERENCES fare.source_registry(source_id),
    updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_fare_rules_mode ON fare.rules(mode);

-- ---------------------------------------------------------------------------
-- fare.history — append-only audit log of rule changes.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fare.history (
    history_id      bigserial PRIMARY KEY,
    rule_id         text NOT NULL REFERENCES fare.rules(rule_id),
    changed_at      timestamptz NOT NULL DEFAULT now(),
    changed_by      text,
    snapshot        jsonb NOT NULL,
    source_id       text REFERENCES fare.source_registry(source_id)
);
CREATE INDEX IF NOT EXISTS idx_fare_history_rule ON fare.history(rule_id);

-- ---------------------------------------------------------------------------
-- fare.route_fares — precomputed directed fares for BRTA-style routes.
-- Replaces legacy brta_fare_segments.csv.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fare.route_fares (
    fare_id         bigserial PRIMARY KEY,
    route_id        bigint REFERENCES transit.routes(route_id) ON DELETE CASCADE,
    from_stop_id    bigint REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
    to_stop_id      bigint REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
    distance_km     numeric(10,3),
    fare_tk         numeric(10,2),
    fare_per_km_tk  numeric(10,3),
    minimum_fare_tk numeric(10,2),
    calculation     text,
    source_id       text REFERENCES fare.source_registry(source_id),
    confidence      numeric(4,3) NOT NULL DEFAULT 0.950
);
CREATE INDEX IF NOT EXISTS idx_route_fares_route ON fare.route_fares(route_id);
CREATE INDEX IF NOT EXISTS idx_route_fares_pair  ON fare.route_fares(from_stop_id, to_stop_id);

-- ---------------------------------------------------------------------------
-- fare.rickshaw_estimates — distance-bucketed rickshaw/CNG/auto fares.
-- Replaces legacy rickshaw_auto_estimated_fares.csv.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fare.rickshaw_estimates (
    distance_km_bucket numeric(5,2) PRIMARY KEY,
    rickshaw_tk        numeric(10,2),
    auto_tk            numeric(10,2),
    cng_tk             numeric(10,2),
    calculation        text,
    fare_type          text,
    source_id          text REFERENCES fare.source_registry(source_id),
    confidence         numeric(4,3) NOT NULL DEFAULT 0.500
);

-- ---------------------------------------------------------------------------
-- crowd.trip_reports — user-submitted fare observations.
-- Mirrors (but does not replace) the legacy user_fare_reports table.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS crowd.trip_reports (
    report_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id_hash        text,
    trip_started_at     timestamptz,
    trip_ended_at       timestamptz,
    origin_place_id     bigint REFERENCES geo.places(place_id),
    origin_text         text,
    origin_latitude     double precision,
    origin_longitude    double precision,
    destination_place_id bigint REFERENCES geo.places(place_id),
    destination_text    text,
    destination_latitude double precision,
    destination_longitude double precision,
    transport_mode      text NOT NULL,
    bus_service_label   text,
    route_id_if_known   bigint REFERENCES transit.routes(route_id),
    fare_paid_tk        numeric(10,2) CHECK (fare_paid_tk >= 0),
    passenger_count     integer DEFAULT 1 CHECK (passenger_count > 0),
    payment_type        text,
    traffic_level       text,
    user_confidence     text,
    receipt_or_photo_url text,
    device_location_verified boolean DEFAULT FALSE,
    moderation_status   text NOT NULL DEFAULT 'pending'
                        CHECK (moderation_status IN ('pending','approved','rejected')),
    dedupe_key          text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    source_type         text NOT NULL DEFAULT 'user_report'
);
CREATE INDEX IF NOT EXISTS idx_trip_reports_pair ON crowd.trip_reports(origin_place_id, destination_place_id, transport_mode);
CREATE INDEX IF NOT EXISTS idx_trip_reports_mode  ON crowd.trip_reports(transport_mode, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_trip_reports_dedupe ON crowd.trip_reports(dedupe_key) WHERE dedupe_key IS NOT NULL;

-- ---------------------------------------------------------------------------
-- fare.coverage_stats — materialized view for "Coverage by district".
-- Refresh after each ETL run.
-- ---------------------------------------------------------------------------
CREATE MATERIALIZED VIEW IF NOT EXISTS fare.coverage_stats AS
SELECT
    COALESCE(p.district, 'UNKNOWN') AS district,
    COALESCE(p.division, 'UNKNOWN') AS division,
    COUNT(DISTINCT p.place_id) FILTER (WHERE p.type = 'bus_stop')                  AS bus_stops,
    COUNT(DISTINCT p.place_id) FILTER (WHERE p.type = 'station')                  AS stations,
    COUNT(DISTINCT p.place_id) FILTER (WHERE p.type = 'terminal')                 AS terminals,
    COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'bus')                      AS bus_routes,
    COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'metro')                    AS metro_routes,
    COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'rail')                     AS rail_routes,
    COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode IN ('launch','ferry'))        AS water_routes,
    COUNT(DISTINCT e.education_id)                                                AS education_pois,
    NOW()                                                                        AS refreshed_at
FROM geo.places p
LEFT JOIN transit.stops s
       ON s.place_id = p.place_id
LEFT JOIN transit.routes r
       ON r.route_id IN (SELECT route_id FROM transit.route_stops rs WHERE rs.stop_id = s.stop_id)
LEFT JOIN poi.education e
       ON e.place_id = p.place_id
GROUP BY COALESCE(p.district, 'UNKNOWN'), COALESCE(p.division, 'UNKNOWN');

CREATE UNIQUE INDEX IF NOT EXISTS uq_coverage_stats ON fare.coverage_stats(district, division);
