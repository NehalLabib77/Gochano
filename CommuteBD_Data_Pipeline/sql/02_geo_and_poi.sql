-- ============================================================================
-- CommuteBD Data Pipeline — Step 2
-- geo.* (administrative units, places) + poi.* (education, key_places)
-- ============================================================================

-- ---------------------------------------------------------------------------
-- geo.admin_units — divisions, districts, upazilas
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS geo.admin_units (
    admin_id      bigserial PRIMARY KEY,
    level         text NOT NULL CHECK (level IN ('division', 'district', 'upazila', 'city')),
    parent_id     bigint REFERENCES geo.admin_units(admin_id) ON DELETE SET NULL,
    division      text,
    district      text,
    upazila       text,
    city          text,
    iso_code      text,
    geom          geometry(MultiPolygon, 4326),
    source_id     text REFERENCES fare.source_registry(source_id),
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (level, COALESCE(division,''), COALESCE(district,''), COALESCE(upazila,''), COALESCE(city,''))
);
CREATE INDEX IF NOT EXISTS idx_admin_units_level    ON geo.admin_units(level);
CREATE INDEX IF NOT EXISTS idx_admin_units_district ON geo.admin_units(district);
CREATE INDEX IF NOT EXISTS idx_admin_units_upazila  ON geo.admin_units(upazila);
CREATE INDEX IF NOT EXISTS idx_admin_units_geom     ON geo.admin_units USING GIST(geom);

-- ---------------------------------------------------------------------------
-- geo.places — searchable national place database
-- (single canonical table — also used as the OSM/places import target)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS geo.places (
    place_id      bigserial PRIMARY KEY,
    external_id   text,                          -- e.g. PLC0001, OSM node id
    source_id     text REFERENCES fare.source_registry(source_id),
    name          text NOT NULL,
    name_bn       text,
    name_normalized text NOT NULL,               -- lowercase, trim, no punctuation
    type          text NOT NULL CHECK (type IN (
                     'place', 'suburb', 'neighbourhood', 'bus_stop', 'station',
                     'terminal', 'landmark', 'hospital', 'office', 'other'
                 )),
    subtype       text,
    division      text,
    district      text,
    upazila       text,
    latitude      double precision,
    longitude     double precision,
    geom          geometry(Point, 4326),
    geocode_status text NOT NULL DEFAULT 'pending'
                  CHECK (geocode_status IN ('verified', 'pending', 'failed', 'external_only')),
    confidence    numeric(4,3) NOT NULL DEFAULT 0.000
                  CHECK (confidence >= 0 AND confidence <= 1),
    is_active     boolean NOT NULL DEFAULT TRUE,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, external_id)
);
CREATE INDEX IF NOT EXISTS idx_places_name_trgm    ON geo.places USING GIN(name_normalized gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_places_name         ON geo.places(name_normalized);
CREATE INDEX IF NOT EXISTS idx_places_district     ON geo.places(district);
CREATE INDEX IF NOT EXISTS idx_places_upazila      ON geo.places(upazila);
CREATE INDEX IF NOT EXISTS idx_places_geom         ON geo.places USING GIST(geom);
CREATE INDEX IF NOT EXISTS idx_places_source       ON geo.places(source_id);
CREATE INDEX IF NOT EXISTS idx_places_confidence   ON geo.places(confidence);

-- Trigram helper trigger — keep name_normalized in sync.
CREATE OR REPLACE FUNCTION geo.normalize_place_name() RETURNS trigger AS $$
BEGIN
    NEW.name_normalized := lower(regexp_replace(coalesce(NEW.name,''), '[^[:alnum:][:space:]]', '', 'g'));
    NEW.name_normalized := regexp_replace(NEW.name_normalized, '\s+', ' ', 'g');
    NEW.name_normalized := trim(NEW.name_normalized);
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_places_normalize ON geo.places;
CREATE TRIGGER trg_places_normalize
    BEFORE INSERT OR UPDATE OF name ON geo.places
    FOR EACH ROW EXECUTE FUNCTION geo.normalize_place_name();

-- ---------------------------------------------------------------------------
-- poi.key_places — OSM key_places.csv target
-- (a thin projection over geo.places + extra metadata)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS poi.key_places (
    key_place_id    bigserial PRIMARY KEY,
    place_id        bigint NOT NULL REFERENCES geo.places(place_id) ON DELETE CASCADE,
    category        text NOT NULL,           -- market, government, religious, park, …
    osm_id          text,
    source_id       text REFERENCES fare.source_registry(source_id),
    tags            jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (source_id, osm_id)
);
CREATE INDEX IF NOT EXISTS idx_key_places_place   ON poi.key_places(place_id);
CREATE INDEX IF NOT EXISTS idx_key_places_cat     ON poi.key_places(category);

-- ---------------------------------------------------------------------------
-- poi.education — EIIN-coded schools/colleges/universities
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS poi.education (
    education_id    bigserial PRIMARY KEY,
    eiin            text UNIQUE,
    name            text NOT NULL,
    name_bn         text,
    level           text CHECK (level IN ('primary', 'secondary', 'higher_secondary',
                                         'college', 'university', 'madrasa', 'technical', 'other')),
    management      text,                    -- government, private, mpo, …
    division        text,
    district        text,
    upazila         text,
    place_id        bigint REFERENCES geo.places(place_id) ON DELETE SET NULL,
    latitude        double precision,
    longitude       double precision,
    geom            geometry(Point, 4326),
    source_id       text REFERENCES fare.source_registry(source_id),
    confidence      numeric(4,3) NOT NULL DEFAULT 0.800,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_education_name_trgm ON poi.education USING GIN(name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_education_district  ON poi.education(district);
CREATE INDEX IF NOT EXISTS idx_education_level     ON poi.education(level);
CREATE INDEX IF NOT EXISTS idx_education_geom      ON poi.education USING GIST(geom);

-- ---------------------------------------------------------------------------
-- Stop aliases — bridges raw spellings (community bus, OSM variant names)
-- to canonical places.  Fuzzy search uses pg_trgm; the alias map itself is
-- authored by the alias resolution ETL step.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS geo.place_aliases (
    alias_id        bigserial PRIMARY KEY,
    raw_name        text NOT NULL,
    raw_name_normalized text NOT NULL,
    place_id        bigint NOT NULL REFERENCES geo.places(place_id) ON DELETE CASCADE,
    match_score     numeric(4,3) NOT NULL DEFAULT 1.000,
    match_method    text NOT NULL CHECK (match_method IN ('exact','manual','fuzzy_high','fuzzy_low','unmatched')),
    needs_review    boolean NOT NULL DEFAULT FALSE,
    source_id       text REFERENCES fare.source_registry(source_id),
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_aliases_raw_trgm ON geo.place_aliases USING GIN(raw_name_normalized gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_aliases_place    ON geo.place_aliases(place_id);
