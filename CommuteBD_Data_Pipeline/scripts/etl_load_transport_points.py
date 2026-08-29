"""Normalise the transport points into ``transit.stops``.

The brief calls for collapsing:

    osm_transport_points.csv
    bus_stops_osm.csv
    transport_hubs_osm.csv

into a single canonical table.  In v1 we don't yet have those raw
files; instead we infer transport stops from the existing places.csv
plus the metro_stations.csv canonical list.

Each stop is keyed by ``(source_id, external_id, mode)`` and references
the matching ``geo.places`` row when the place is geocoded.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


PLACES_CSV = PATHS.raw_csv / "places.csv"
METRO_CSV = PATHS.raw_csv / "metro_stations.csv"
BUS_SERVICES_CSV = PATHS.raw_csv / "bus_services.csv"
BUS_SERVICE_STOPS_CSV = PATHS.raw_csv / "bus_service_stops.csv"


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


def load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# Inference rules
# ---------------------------------------------------------------------------

# Heuristic: places whose name ends with one of these suffixes are
# treated as transport-relevant stops.  This is deliberately conservative
# because every inferred bus stop increases the size of the routing graph.
BUS_STOP_HINTS = (
    "bus stop",
    "bus stand",
    "bus counter",
    "bus depot",
    "counter",
    "stand",
)
TERMINAL_HINTS = (
    "terminal",
    "ghat",
    "sadarghat",
    "launch ghat",
    "ferry ghat",
)


def classify_place(name: str) -> tuple[str, str] | None:
    """Return (type, subtype) if a place looks like a transport point."""
    n = name.lower()
    for hint in BUS_STOP_HINTS:
        if hint in n:
            return ("bus_stop", hint.replace(" ", "_"))
    for hint in TERMINAL_HINTS:
        if hint in n:
            return ("terminal", hint.replace(" ", "_"))
    return None


def build_stops_from_places(places: list[dict[str, str]]) -> list[dict[str, object]]:
    stops: list[dict[str, object]] = []
    for row in places:
        name_en = _norm(row.get("name_en"))
        if not name_en:
            continue
        cls = classify_place(name_en)
        if cls is None:
            continue
        lat = _to_float(row.get("latitude"))
        lon = _to_float(row.get("longitude"))
        stops.append(
            {
                "external_id": _norm(row.get("place_id")),
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
                "name": name_en,
                "name_bn": _norm(row.get("name_bn")) or None,
                "mode": cls[0] if cls[0] != "terminal" else "terminal",
                "latitude": lat,
                "longitude": lon,
                "verified": False,
                "confidence": 0.50,            # inferred from naming hint
                "external_place_id": _norm(row.get("place_id")),
                "geocode_status": _norm(row.get("geocode_status")) or "pending",
            }
        )
    return stops


def build_stops_from_metro(metro_rows: list[dict[str, str]]) -> list[dict[str, object]]:
    stops: list[dict[str, object]] = []
    for row in metro_rows:
        sid = _norm(row.get("station_id"))
        if not sid:
            continue
        lat = _to_float(row.get("latitude"))
        lon = _to_float(row.get("longitude"))
        stops.append(
            {
                "external_id": sid,
                "source_id": _norm(row.get("source_id")) or "SRC_DMTCL_STATIONS",
                "name": _norm(row.get("name_en")),
                "name_bn": _norm(row.get("name_bn")) or None,
                "mode": "metro",
                "latitude": lat,
                "longitude": lon,
                "verified": _norm(row.get("operational_status")).lower() == "in_service",
                "confidence": 0.95,
                "line_id": _norm(row.get("line_id")) or None,
                "operational_status": _norm(row.get("operational_status")) or None,
                "external_place_id": None,     # metro stations may not be in places
            }
        )
    return stops


def dedupe_stops(stops: list[dict[str, object]]) -> list[dict[str, object]]:
    """Drop exact duplicates by (source, external_id, mode)."""
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, object]] = []
    for stop in stops:
        key = (
            str(stop.get("source_id") or ""),
            str(stop.get("external_id") or ""),
            str(stop.get("mode") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(stop)
    return out


# ---------------------------------------------------------------------------
# Output writers
# ---------------------------------------------------------------------------

def write_processed_csv(stops: list[dict[str, object]]) -> None:
    ensure_dirs()
    headers = [
        "external_id", "source_id", "name", "name_bn", "mode",
        "latitude", "longitude", "verified", "confidence",
        "external_place_id", "line_id", "operational_status",
    ]
    out = [",".join(headers)]
    for stop in stops:
        cells = []
        for h in headers:
            v = stop.get(h)
            if v is None:
                cells.append("")
            else:
                text = str(v)
                if any(ch in text for ch in (",", "\n", "\"")):
                    text = "\"" + text.replace("\"", "\"\"") + "\""
                cells.append(text)
        out.append(",".join(cells))
    (PATHS.processed / "transit_stops.csv").write_text("\n".join(out) + "\n", encoding="utf-8")


def write_to_db(stops: list[dict[str, object]], dsn: str) -> None:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg is required for database mode.") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
            cur.execute("CREATE SCHEMA IF NOT EXISTS transit;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS transit.stops (
                    stop_id         bigserial PRIMARY KEY,
                    external_id     text,
                    source_id       text,
                    name            text NOT NULL,
                    name_bn         text,
                    name_normalized text NOT NULL,
                    mode            text NOT NULL,
                    place_id        bigint REFERENCES geo.places(place_id) ON DELETE SET NULL,
                    latitude        double precision,
                    longitude       double precision,
                    geom            geometry(Point, 4326),
                    verified        boolean NOT NULL DEFAULT FALSE,
                    confidence      numeric(4,3) NOT NULL DEFAULT 0,
                    is_active       boolean NOT NULL DEFAULT TRUE,
                    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
                    created_at      timestamptz NOT NULL DEFAULT now(),
                    updated_at      timestamptz NOT NULL DEFAULT now(),
                    UNIQUE (source_id, external_id, mode)
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_stops_geom ON transit.stops USING GIST(geom);")

            for stop in stops:
                cur.execute(
                    """
                    INSERT INTO transit.stops(
                        external_id, source_id, name, name_bn, name_normalized,
                        mode, latitude, longitude, geom, verified, confidence, metadata
                    )
                    VALUES (
                        %(external_id)s, %(source_id)s, %(name)s, %(name_bn)s,
                        lower(regexp_replace(%(name)s, '[^[:alnum:][:space:]]', '', 'g')),
                        %(mode)s, %(latitude)s, %(longitude)s,
                        CASE WHEN %(latitude)s IS NULL OR %(longitude)s IS NULL THEN NULL
                             ELSE ST_SetSRID(ST_MakePoint(%(longitude)s, %(latitude)s), 4326) END,
                        %(verified)s, %(confidence)s,
                        %(metadata)s::jsonb
                    )
                    ON CONFLICT (source_id, external_id, mode) DO UPDATE SET
                        name = EXCLUDED.name,
                        name_bn = EXCLUDED.name_bn,
                        latitude = EXCLUDED.latitude,
                        longitude = EXCLUDED.longitude,
                        geom = EXCLUDED.geom,
                        verified = EXCLUDED.verified,
                        confidence = EXCLUDED.confidence,
                        metadata = EXCLUDED.metadata,
                        updated_at = now();
                    """,
                    {
                        "external_id": stop.get("external_id"),
                        "source_id": stop.get("source_id"),
                        "name": stop.get("name"),
                        "name_bn": stop.get("name_bn"),
                        "mode": stop.get("mode"),
                        "latitude": stop.get("latitude"),
                        "longitude": stop.get("longitude"),
                        "verified": stop.get("verified"),
                        "confidence": stop.get("confidence"),
                        "metadata": "{}",
                    }
                    | (
                        {"external_place_id": stop.get("external_place_id")}
                        if stop.get("external_place_id")
                        else {}
                    ),
                )

                # Bind stop to the matching geo.places row by external_id.
                if stop.get("external_place_id"):
                    cur.execute(
                        """
                        UPDATE transit.stops
                           SET place_id = (SELECT place_id FROM geo.places
                                           WHERE external_id = %s
                                           LIMIT 1)
                         WHERE external_id = %s AND source_id = %s AND mode = %s;
                        """,
                        (
                            stop.get("external_place_id"),
                            stop.get("external_id"),
                            stop.get("source_id"),
                            stop.get("mode"),
                        ),
                    )
        conn.commit()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="Write processed CSV only.")
    parser.add_argument("--db", action="store_true", help="Write to PostgreSQL.")
    args = parser.parse_args()

    places = load_csv(PLACES_CSV)
    metro = load_csv(METRO_CSV)

    inferred = build_stops_from_places(places)
    metro_stops = build_stops_from_metro(metro)
    stops = dedupe_stops(inferred + metro_stops)

    if args.csv or not args.db:
        write_processed_csv(stops)
        print(f"Wrote {len(stops)} transit stops to {PATHS.processed}/transit_stops.csv")

    if args.db:
        from scripts.pipeline_config import get_pg_dsn
        try:
            dsn = get_pg_dsn()
        except Exception as exc:
            print(f"Skipping database write: {exc}")
            return
        write_to_db(stops, dsn)
        print(f"Loaded {len(stops)} transit stops into the database.")


if __name__ == "__main__":
    main()