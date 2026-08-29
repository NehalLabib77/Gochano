"""Load places + aliases into ``geo.places`` and ``geo.place_aliases``.

Reads:
    raw/v1_core_csv/places.csv          (BRTA canonical place list)
    raw/v1_core_csv/stop_aliases.csv    (community → canonical mappings)
    raw/v1_core_csv/geocoding_queue.csv (work queue; merged in as 'pending' rows)

Writes:
    processed/places.csv                 (normalized places)
    processed/place_aliases.csv          (alias → place_id mapping)
    And into the database when --db is passed.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


PLACES_CSV = PATHS.raw_csv / "places.csv"
ALIASES_CSV = PATHS.raw_csv / "stop_aliases.csv"
GEOCODING_CSV = PATHS.raw_csv / "geocoding_queue.csv"


def _norm(value: str | None) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _to_float(value: str | None):
    if value in (None, "", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_places_csv() -> list[dict[str, str]]:
    with PLACES_CSV.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def load_aliases_csv() -> list[dict[str, str]]:
    if not ALIASES_CSV.exists():
        return []
    with ALIASES_CSV.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def load_geocoding_csv() -> list[dict[str, str]]:
    if not GEOCODING_CSV.exists():
        return []
    with GEOCODING_CSV.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

def normalize_places(rows: Iterable[dict[str, str]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for row in rows:
        place_id = _norm(row.get("place_id"))
        name_en = _norm(row.get("name_en"))
        if not place_id or not name_en:
            continue
        lat = _to_float(row.get("latitude"))
        lon = _to_float(row.get("longitude"))
        out.append(
            {
                "external_id": place_id,
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
                "name": name_en,
                "name_bn": _norm(row.get("name_bn")) or None,
                "type": "place",
                "subtype": None,
                "latitude": lat,
                "longitude": lon,
                "geocode_status": _norm(row.get("geocode_status")) or "pending",
                "confidence": 0.95 if (lat is not None and lon is not None) else 0.50,
            }
        )
    return out


def normalize_aliases(
    aliases: Iterable[dict[str, str]],
    place_lookup: dict[str, str],
) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for row in aliases:
        raw = _norm(row.get("raw_stop_name"))
        canonical = _norm(row.get("canonical_place_id"))
        if not raw or not canonical:
            continue
        if canonical not in place_lookup:
            # Skip aliases that point to a place we never imported.
            continue
        match_method = _norm(row.get("match_method")) or "manual"
        if match_method not in {"exact", "manual", "fuzzy_high", "fuzzy_low", "unmatched"}:
            match_method = "manual"
        out.append(
            {
                "raw_name": raw,
                "raw_name_normalized": _norm(row.get("normalized_stop_name")).lower(),
                "external_place_id": canonical,
                "match_score": _to_float(row.get("match_score")) or 0.0,
                "match_method": match_method,
                "needs_review": str(row.get("needs_manual_review") or "").lower() in {"yes", "true", "1"},
                "source_id": _norm(row.get("source_id")) or None,
            }
        )
    return out


def write_processed_csv(
    places: list[dict[str, object]],
    aliases: list[dict[str, object]],
) -> None:
    ensure_dirs()
    (PATHS.processed / "places.csv").write_text(
        _to_csv(
            places,
            [
                "external_id", "source_id", "name", "name_bn",
                "type", "subtype", "latitude", "longitude",
                "geocode_status", "confidence",
            ],
        ),
        encoding="utf-8",
    )
    (PATHS.processed / "place_aliases.csv").write_text(
        _to_csv(
            aliases,
            [
                "raw_name", "raw_name_normalized", "external_place_id",
                "match_score", "match_method", "needs_review", "source_id",
            ],
        ),
        encoding="utf-8",
    )


def _to_csv(rows: list[dict[str, object]], headers: list[str]) -> str:
    if not rows:
        return ",".join(headers) + "\n"
    out = [",".join(headers)]
    for row in rows:
        out.append(",".join(_cell(row.get(h)) for h in headers))
    return "\n".join(out) + "\n"


def _cell(value) -> str:
    if value is None:
        return ""
    text = str(value)
    if any(ch in text for ch in (",", "\n", "\"")):
        text = "\"" + text.replace("\"", "\"\"") + "\""
    return text


# ---------------------------------------------------------------------------
# Database writer
# ---------------------------------------------------------------------------

def write_to_db(
    places: list[dict[str, object]],
    aliases: list[dict[str, object]],
    dsn: str,
) -> None:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg is required for database mode.") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
            cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")
            cur.execute("CREATE SCHEMA IF NOT EXISTS geo;")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS geo.places (
                    place_id         bigserial PRIMARY KEY,
                    external_id      text,
                    source_id        text,
                    name             text NOT NULL,
                    name_bn          text,
                    name_normalized  text NOT NULL,
                    type             text NOT NULL,
                    subtype          text,
                    division         text,
                    district         text,
                    upazila          text,
                    latitude         double precision,
                    longitude        double precision,
                    geom             geometry(Point, 4326),
                    geocode_status   text NOT NULL DEFAULT 'pending',
                    confidence       numeric(4,3) NOT NULL DEFAULT 0,
                    is_active        boolean NOT NULL DEFAULT TRUE,
                    created_at       timestamptz NOT NULL DEFAULT now(),
                    updated_at       timestamptz NOT NULL DEFAULT now(),
                    UNIQUE (source_id, external_id)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS geo.place_aliases (
                    alias_id             bigserial PRIMARY KEY,
                    raw_name             text NOT NULL,
                    raw_name_normalized  text NOT NULL,
                    place_id             bigint REFERENCES geo.places(place_id) ON DELETE CASCADE,
                    match_score          numeric(4,3),
                    match_method         text,
                    needs_review         boolean NOT NULL DEFAULT FALSE,
                    source_id            text,
                    created_at           timestamptz NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_places_name ON geo.places(name_normalized);")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_places_name_trgm "
                "ON geo.places USING GIN(name_normalized gin_trgm_ops);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_places_geom ON geo.places USING GIST(geom);"
            )

            # Wipe and reload — places are immutable seed data, easier to
            # re-import than diff.
            cur.execute("TRUNCATE geo.place_aliases RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE geo.places RESTART IDENTITY CASCADE;")

            for place in places:
                lat = place.get("latitude")
                lon = place.get("longitude")
                geom_sql = "NULL"
                if lat is not None and lon is not None:
                    geom_sql = "ST_SetSRID(ST_MakePoint(%s, %s), 4326)"
                cur.execute(
                    f"""
                    INSERT INTO geo.places(
                        external_id, source_id, name, name_bn,
                        name_normalized, type, subtype,
                        latitude, longitude, geom,
                        geocode_status, confidence
                    )
                    VALUES (
                        %(external_id)s, %(source_id)s, %(name)s, %(name_bn)s,
                        lower(regexp_replace(%(name)s, '[^[:alnum:][:space:]]', '', 'g')),
                        %(type)s, %(subtype)s,
                        %(latitude)s, %(longitude)s, {geom_sql},
                        %(geocode_status)s, %(confidence)s
                    );
                    """,
                    {
                        "external_id": place.get("external_id"),
                        "source_id": place.get("source_id"),
                        "name": place.get("name"),
                        "name_bn": place.get("name_bn"),
                        "type": place.get("type"),
                        "subtype": place.get("subtype"),
                        "latitude": lat,
                        "longitude": lon,
                        "geocode_status": place.get("geocode_status"),
                        "confidence": place.get("confidence"),
                    } | (
                        {"geom_lon": lon, "geom_lat": lat} if geom_sql != "NULL" else {}
                    ),
                )
                if geom_sql != "NULL":
                    cur.execute(
                        "UPDATE geo.places SET geom = ST_SetSRID(ST_MakePoint(%s, %s), 4326) "
                        "WHERE external_id = %s AND source_id = %s;",
                        (lon, lat, place.get("external_id"), place.get("source_id")),
                    )

            for alias in aliases:
                cur.execute(
                    """
                    INSERT INTO geo.place_aliases(
                        raw_name, raw_name_normalized, place_id,
                        match_score, match_method, needs_review, source_id
                    )
                    SELECT %(raw_name)s, %(raw_name_normalized)s, p.place_id,
                           %(match_score)s, %(match_method)s, %(needs_review)s, %(source_id)s
                    FROM geo.places p
                    WHERE p.external_id = %(external_place_id)s
                    LIMIT 1;
                    """,
                    alias,
                )
        conn.commit()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="Write processed CSVs only.")
    parser.add_argument("--db", action="store_true", help="Write to PostgreSQL.")
    args = parser.parse_args()

    places_raw = load_places_csv()
    aliases_raw = load_aliases_csv()

    places = normalize_places(places_raw)
    place_lookup = {str(p["external_id"]): str(p["external_id"]) for p in places}
    aliases = normalize_aliases(aliases_raw, place_lookup)

    if args.csv or not args.db:
        write_processed_csv(places, aliases)
        print(
            f"Wrote {len(places)} places and {len(aliases)} aliases to "
            f"{PATHS.processed}/."
        )

    if args.db:
        from scripts.pipeline_config import get_pg_dsn
        try:
            dsn = get_pg_dsn()
        except Exception as exc:
            print(f"Skipping database write: {exc}")
            return
        write_to_db(places, aliases, dsn)
        print(f"Loaded {len(places)} places and {len(aliases)} aliases into the database.")


if __name__ == "__main__":
    main()
