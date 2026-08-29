-- ============================================================================
-- CommuteBD Data Pipeline — Step 1
-- PostGIS extension, schemas, reference tables.
--
-- Run order: 01 → 02 → 03 → 04 → 05 (or via `scripts/run_pipeline.sh`).
-- This file is idempotent: safe to re-run on an existing database.
-- ============================================================================

-- Required PostgreSQL extensions.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;        -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS btree_gin;       -- composite GIN indexes

-- Logical schemas — keep one bucket per concern.
CREATE SCHEMA IF NOT EXISTS staging;           -- raw-import landing area
CREATE SCHEMA IF NOT EXISTS geo;               -- administrative + place geography
CREATE SCHEMA IF NOT EXISTS poi;               -- education / key places / hubs
CREATE SCHEMA IF NOT EXISTS transit;           -- bus/metro/rail/water stops+routes
CREATE SCHEMA IF NOT EXISTS routing;           -- nodes/edges/transfers (graph)
CREATE SCHEMA IF NOT EXISTS fare;              -- fare rules, fare history, crowd
CREATE SCHEMA IF NOT EXISTS crowd;             -- user trip reports (schema alias)

-- Reference table: every dataset row should resolve to a known source.
CREATE TABLE IF NOT EXISTS fare.source_registry (
    source_id        text PRIMARY KEY,
    title            text NOT NULL,
    source_type      text,           -- official_government | community_github | historical | …
    url              text,
    source_date      text,
    reliability      text,           -- high | medium_high | medium | medium_low | low | high_historical
    recommended_use  text,
    notes            text,
    ingested_at      timestamptz NOT NULL DEFAULT now()
);

-- Confidence lookup table — drives fare/route confidence labels.
CREATE TABLE IF NOT EXISTS fare.confidence_levels (
    level             text PRIMARY KEY,    -- e.g. 'official', 'verified', 'inferred', 'estimated'
    score_min         numeric(4,3) NOT NULL CHECK (score_min >= 0 AND score_min <= 1),
    score_max         numeric(4,3) NOT NULL CHECK (score_max >= 0 AND score_max <= 1),
    label_en          text NOT NULL,
    description_en    text NOT NULL
);

INSERT INTO fare.confidence_levels(level, score_min, score_max, label_en, description_en) VALUES
    ('official',   0.95, 1.00, 'Official',
        'Government-issued route or fare (BRTA, DMTCL, Bangladesh Railway).'),
    ('verified',   0.80, 0.94, 'Verified',
        'Source data cross-checked against at least one independent dataset.'),
    ('inferred',   0.60, 0.79, 'Inferred',
        'Match derived algorithmically or by stop alias resolution; verify before use.'),
    ('estimated',  0.40, 0.59, 'Estimated',
        'Project-rule estimate such as 17 BDT/km rickshaw; treat as a planning hint only.'),
    ('unknown',    0.00, 0.39, 'Unknown',
        'No confidence data — do not present as fact.')
ON CONFLICT (level) DO UPDATE SET
    score_min      = EXCLUDED.score_min,
    score_max      = EXCLUDED.score_max,
    label_en       = EXCLUDED.label_en,
    description_en = EXCLUDED.description_en;

-- Bangladesh bounding box — used by validation harness.
CREATE TABLE IF NOT EXISTS geo.country_bounds (
    iso_a3        text PRIMARY KEY,
    country_name  text NOT NULL,
    min_lat       numeric(9,6) NOT NULL,
    max_lat       numeric(9,6) NOT NULL,
    min_lon       numeric(9,6) NOT NULL,
    max_lon       numeric(9,6) NOT NULL
);

INSERT INTO geo.country_bounds(iso_a3, country_name, min_lat, max_lat, min_lon, max_lon)
VALUES ('BGD', 'Bangladesh', 20.55, 26.65, 88.00, 92.70)
ON CONFLICT (iso_a3) DO UPDATE SET
    country_name = EXCLUDED.country_name,
    min_lat = EXCLUDED.min_lat,
    max_lat = EXCLUDED.max_lat,
    min_lon = EXCLUDED.min_lon,
    max_lon = EXCLUDED.max_lon;
