"""Populate ``transit.routes`` + ``transit.route_stops`` + ``fare.route_fares``.

This is the single most important ETL step per the brief — without
ordered stop lists per route, the graph is just dots on a map.

Inputs:
    raw/v1_core_csv/brta_routes.csv          (official BRTA route metadata)
    raw/v1_core_csv/brta_route_stops.csv     (ordered official stops)
    raw/v1_core_csv/brta_fare_segments.csv   (directed precomputed fares)
    raw/v1_core_csv/bus_services.csv         (operator + variant metadata)
    raw/v1_core_csv/bus_service_stops.csv    (community stop sequences)
    raw/v1_core_csv/service_route_matches.csv (matched operator → BRTA)
    raw/v1_core_csv/rickshaw_auto_estimated_fares.csv (fallback estimates)

Outputs (CSV):
    processed/transit_routes.csv
    processed/transit_route_stops.csv
    processed/transit_bus_companies.csv
    processed/fare_route_fares.csv
    processed/fare_rickshaw_estimates.csv

Outputs (DB):
    transit.routes
    transit.route_stops
    transit.bus_companies
    transit.bus_routes
    fare.route_fares
    fare.rickshaw_estimates
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


ROUTES_CSV = PATHS.raw_csv / "brta_routes.csv"
ROUTE_STOPS_CSV = PATHS.raw_csv / "brta_route_stops.csv"
FARE_SEGMENTS_CSV = PATHS.raw_csv / "brta_fare_segments.csv"
SERVICES_CSV = PATHS.raw_csv / "bus_services.csv"
SERVICE_STOPS_CSV = PATHS.raw_csv / "bus_service_stops.csv"
SERVICE_MATCHES_CSV = PATHS.raw_csv / "service_route_matches.csv"
RICKAW_CSV = PATHS.raw_csv / "rickshaw_auto_estimated_fares.csv"


def _norm(value):
    if value is None:
        return ""
    return str(value).strip()


def _to_float(value):
    if value in (None, "", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value):
    if value in (None, "", "None"):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# Route + stop loading
# ---------------------------------------------------------------------------

def load_brta_routes() -> list[dict[str, object]]:
    rows = load_csv(ROUTES_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        rid = _norm(row.get("route_id"))
        if not rid:
            continue
        out.append(
            {
                "external_id": rid,
                "mode": "bus",
                "operator_name": "BRTA",
                "operator_name_bn": "বিআরটিএ",
                "route_code": _norm(row.get("route_code_en")) or None,
                "route_name": _norm(row.get("route_name_en")) or None,
                "route_name_bn": _norm(row.get("route_name_bn")) or None,
                "origin_name": _norm(row.get("origin_name_en")) or None,
                "destination_name": _norm(row.get("destination_name_en")) or None,
                "total_distance_km": _to_float(row.get("total_distance_km")),
                "stop_count": _to_int(row.get("stop_count")),
                "fare_per_km_tk": _to_float(row.get("fare_per_km_tk")),
                "minimum_fare_tk": _to_float(row.get("minimum_fare_tk")),
                "max_fare_tk": None,
                "is_active": str(row.get("live_use") or "").lower() in {"yes", "true", "1"},
                "live_use": str(row.get("live_use") or "").lower() in {"yes", "true", "1"},
                "confidence": 0.95,
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
            }
        )
    return out


def load_brta_route_stops() -> list[dict[str, object]]:
    rows = load_csv(ROUTE_STOPS_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        rid = _norm(row.get("route_id"))
        seq = _to_int(row.get("stop_sequence"))
        if not rid or seq is None:
            continue
        out.append(
            {
                "route_external_id": rid,
                "stop_sequence": seq,
                "external_place_id": _norm(row.get("place_id")) or None,
                "stop_name": _norm(row.get("stop_name_en")) or None,
                "cumulative_distance_km": _to_float(row.get("cumulative_distance_km")),
                "segment_distance_km": _to_float(row.get("segment_distance_from_previous_km")),
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
                "confidence": 0.95,
            }
        )
    return out


def load_brta_fare_segments() -> list[dict[str, object]]:
    rows = load_csv(FARE_SEGMENTS_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        rid = _norm(row.get("route_id"))
        if not rid:
            continue
        out.append(
            {
                "route_external_id": rid,
                "from_external_place_id": _norm(row.get("from_place_id")) or None,
                "to_external_place_id": _norm(row.get("to_place_id")) or None,
                "distance_km": _to_float(row.get("distance_km")),
                "fare_tk": _to_float(row.get("fare_tk")),
                "fare_per_km_tk": _to_float(row.get("fare_per_km_tk")),
                "minimum_fare_tk": _to_float(row.get("minimum_fare_tk")),
                "calculation": _norm(row.get("calculation")) or None,
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
                "confidence": 0.95,
            }
        )
    return out


def load_bus_companies_and_routes() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    services = load_csv(SERVICES_CSV)
    matches = load_csv(SERVICE_MATCHES_CSV)
    match_lookup = {row.get("service_id"): row for row in matches}

    companies: list[dict[str, object]] = []
    bus_routes: list[dict[str, object]] = []

    for row in services:
        sid = _norm(row.get("service_id"))
        if not sid:
            continue
        operator = _norm(row.get("operator_name_en")) or "Unknown Operator"
        companies.append(
            {
                "external_id": sid,
                "operator_name": operator,
                "operator_name_bn": _norm(row.get("operator_name_bn")) or None,
                "service_type": _norm(row.get("service_type")) or None,
                "current_status": _norm(row.get("current_status")) or None,
                "image_url": _norm(row.get("image_url")) or None,
                "source_id": _norm(row.get("source_id")) or "SRC_BUS_GITHUB",
            }
        )
        # Each community service also becomes a virtual route entry so
        # we can store its stops without colliding with BRTA codes.
        match = match_lookup.get(sid) or {}
        bus_routes.append(
            {
                "external_route_id": sid,
                "company_external_id": sid,
                "mode": "bus",
                "operator_name": operator,
                "operator_name_bn": _norm(row.get("operator_name_bn")) or None,
                "route_code": None,
                "route_name": f"{operator} (community)",
                "route_name_bn": None,
                "origin_name": _norm(row.get("start_stop_raw")) or None,
                "destination_name": _norm(row.get("end_stop_raw")) or None,
                "stop_count": _to_int(row.get("stop_count")),
                "live_use": False,
                "best_brta_route_external_id": _norm(match.get("best_brta_route_id")) or None,
                "match_score": _to_float(match.get("match_score")),
                "match_quality": _norm(match.get("match_quality")) or None,
                "verified": str(match.get("verified") or "").lower() in {"yes", "true", "1"},
                "confidence": 0.55 if match else 0.40,
                "source_id": _norm(row.get("source_id")) or "SRC_BUS_GITHUB",
                "time_text": _norm(row.get("time_text")) or None,
            }
        )
    return companies, bus_routes


def load_bus_service_stops() -> list[dict[str, object]]:
    rows = load_csv(SERVICE_STOPS_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        sid = _norm(row.get("service_id"))
        seq = _to_int(row.get("stop_sequence"))
        if not sid or seq is None:
            continue
        out.append(
            {
                "route_external_id": sid,
                "stop_sequence": seq,
                "external_place_id": _norm(row.get("canonical_place_id")) or None,
                "stop_name": _norm(row.get("stop_name_raw")) or _norm(row.get("canonical_name_en")) or None,
                "cumulative_distance_km": None,
                "segment_distance_km": None,
                "source_id": _norm(row.get("source_id")) or "SRC_BUS_GITHUB",
                "confidence": 0.40,
            }
        )
    return out


def load_rickshaw_estimates() -> list[dict[str, object]]:
    rows = load_csv(RICKAW_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        bucket = _to_float(row.get("distance_km"))
        if bucket is None:
            continue
        out.append(
            {
                "distance_km_bucket": round(bucket, 2),
                "rickshaw_tk": _to_float(row.get("rickshaw_estimated_fare_tk")),
                "auto_tk": _to_float(row.get("auto_estimated_fare_tk")),
                "calculation": _norm(row.get("calculation")) or None,
                "fare_type": _norm(row.get("fare_type")) or None,
                "source_id": _norm(row.get("source_id")) or "USER_PROVIDED_ASSUMPTION",
                "confidence": 0.45,
            }
        )
    return out


# ---------------------------------------------------------------------------
# CSV writers
# ---------------------------------------------------------------------------

def _csv_line(values: list) -> str:
    cells = []
    for v in values:
        if v is None:
            cells.append("")
            continue
        text = str(v)
        if any(ch in text for ch in (",", "\n", "\"")):
            text = "\"" + text.replace("\"", "\"\"") + "\""
        cells.append(text)
    return ",".join(cells)


def write_processed_csv(
    routes: list[dict[str, object]],
    route_stops: list[dict[str, object]],
    fare_segments: list[dict[str, object]],
    companies: list[dict[str, object]],
    bus_routes: list[dict[str, object]],
    rickshaw: list[dict[str, object]],
) -> None:
    ensure_dirs()
    headers_routes = [
        "external_id", "mode", "operator_name", "operator_name_bn",
        "route_code", "route_name", "route_name_bn",
        "origin_name", "destination_name", "total_distance_km",
        "stop_count", "fare_per_km_tk", "minimum_fare_tk",
        "live_use", "source_id", "confidence",
    ]
    (PATHS.processed / "transit_routes.csv").write_text(
        "\n".join(
            [",".join(headers_routes)] + [
                _csv_line([r.get(h) for h in headers_routes]) for r in routes
            ]
        ) + "\n",
        encoding="utf-8",
    )

    headers_stops = [
        "route_external_id", "stop_sequence", "external_place_id",
        "stop_name", "cumulative_distance_km", "segment_distance_km",
        "source_id", "confidence",
    ]
    (PATHS.processed / "transit_route_stops.csv").write_text(
        "\n".join(
            [",".join(headers_stops)] + [
                _csv_line([r.get(h) for h in headers_stops]) for r in route_stops
            ]
        ) + "\n",
        encoding="utf-8",
    )

    headers_fares = [
        "route_external_id", "from_external_place_id", "to_external_place_id",
        "distance_km", "fare_tk", "fare_per_km_tk", "minimum_fare_tk",
        "calculation", "source_id", "confidence",
    ]
    (PATHS.processed / "fare_route_fares.csv").write_text(
        "\n".join(
            [",".join(headers_fares)] + [
                _csv_line([r.get(h) for h in headers_fares]) for r in fare_segments
            ]
        ) + "\n",
        encoding="utf-8",
    )

    headers_companies = [
        "external_id", "operator_name", "operator_name_bn",
        "service_type", "current_status", "image_url", "source_id",
    ]
    (PATHS.processed / "transit_bus_companies.csv").write_text(
        "\n".join(
            [",".join(headers_companies)] + [
                _csv_line([c.get(h) for h in headers_companies]) for c in companies
            ]
        ) + "\n",
        encoding="utf-8",
    )

    headers_bus_routes = [
        "external_route_id", "company_external_id", "mode",
        "route_name", "origin_name", "destination_name", "stop_count",
        "best_brta_route_external_id", "match_score", "match_quality",
        "verified", "confidence", "source_id",
    ]
    (PATHS.processed / "transit_bus_routes.csv").write_text(
        "\n".join(
            [",".join(headers_bus_routes)] + [
                _csv_line([r.get(h) for h in headers_bus_routes]) for r in bus_routes
            ]
        ) + "\n",
        encoding="utf-8",
    )

    headers_rick = [
        "distance_km_bucket", "rickshaw_tk", "auto_tk",
        "calculation", "fare_type", "source_id", "confidence",
    ]
    (PATHS.processed / "fare_rickshaw_estimates.csv").write_text(
        "\n".join(
            [",".join(headers_rick)] + [
                _csv_line([r.get(h) for h in headers_rick]) for r in rickshaw
            ]
        ) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Database writers
# ---------------------------------------------------------------------------

def write_to_db(
    routes: list[dict[str, object]],
    route_stops: list[dict[str, object]],
    fare_segments: list[dict[str, object]],
    companies: list[dict[str, object]],
    bus_routes: list[dict[str, object]],
    rickshaw: list[dict[str, object]],
    dsn: str,
) -> None:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg is required for database mode.") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS transit;")
            cur.execute("CREATE SCHEMA IF NOT EXISTS fare;")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS transit.routes (
                    route_id          bigserial PRIMARY KEY,
                    external_id       text NOT NULL,
                    source_id         text,
                    mode              text NOT NULL,
                    operator_name     text,
                    operator_name_bn  text,
                    route_code        text,
                    route_name        text,
                    route_name_bn     text,
                    origin_name       text,
                    destination_name  text,
                    total_distance_km numeric(10,3),
                    stop_count        integer,
                    fare_per_km_tk    numeric(10,3),
                    minimum_fare_tk   numeric(10,2),
                    max_fare_tk       numeric(10,2),
                    is_active         boolean NOT NULL DEFAULT TRUE,
                    live_use          boolean NOT NULL DEFAULT TRUE,
                    confidence        numeric(4,3) NOT NULL DEFAULT 0,
                    metadata          jsonb NOT NULL DEFAULT '{}'::jsonb,
                    created_at        timestamptz NOT NULL DEFAULT now(),
                    updated_at        timestamptz NOT NULL DEFAULT now(),
                    UNIQUE (source_id, external_id, mode)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS transit.route_stops (
                    route_id              bigint NOT NULL REFERENCES transit.routes(route_id) ON DELETE CASCADE,
                    stop_sequence         integer NOT NULL,
                    stop_id               bigint NOT NULL REFERENCES transit.stops(stop_id) ON DELETE RESTRICT,
                    stop_name_snapshot    text NOT NULL,
                    cumulative_distance_km numeric(10,3),
                    segment_distance_km   numeric(10,3),
                    boarding_allowed      boolean NOT NULL DEFAULT TRUE,
                    alighting_allowed     boolean NOT NULL DEFAULT TRUE,
                    source_id             text,
                    confidence            numeric(4,3) NOT NULL DEFAULT 0,
                    PRIMARY KEY (route_id, stop_sequence)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS transit.bus_companies (
                    company_id        bigserial PRIMARY KEY,
                    external_id       text NOT NULL,
                    operator_name     text NOT NULL,
                    operator_name_bn  text,
                    service_type      text,
                    current_status    text,
                    image_url         text,
                    source_id         text,
                    UNIQUE (source_id, external_id)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS transit.bus_routes (
                    bus_route_id          bigserial PRIMARY KEY,
                    company_id            bigint REFERENCES transit.bus_companies(company_id) ON DELETE SET NULL,
                    route_id              bigint NOT NULL REFERENCES transit.routes(route_id) ON DELETE CASCADE,
                    best_brta_route_id    bigint REFERENCES transit.routes(route_id) ON DELETE SET NULL,
                    start_stop_raw        text,
                    end_stop_raw          text,
                    time_text             text,
                    match_score           numeric(6,3),
                    match_quality         text,
                    verified              boolean NOT NULL DEFAULT FALSE,
                    confidence            numeric(4,3) NOT NULL DEFAULT 0,
                    source_id             text,
                    UNIQUE (company_id, route_id)
                );
                """
            )
            cur.execute(
                """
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
                    confidence      numeric(4,3) NOT NULL DEFAULT 0.95,
                    source_id       text,
                    UNIQUE (route_id, from_stop_id, to_stop_id)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS fare.rickshaw_estimates (
                    distance_km_bucket numeric(5,2) PRIMARY KEY,
                    rickshaw_tk        numeric(10,2),
                    auto_tk            numeric(10,2),
                    cng_tk             numeric(10,2),
                    calculation        text,
                    fare_type          text,
                    source_id          text,
                    confidence         numeric(4,3) NOT NULL DEFAULT 0.45
                );
                """
            )

            # Reload canonical tables (idempotent full-replace).
            cur.execute("TRUNCATE transit.route_stops RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE transit.bus_routes RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE transit.routes RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE transit.bus_companies RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE fare.route_fares RESTART IDENTITY CASCADE;")
            cur.execute("TRUNCATE fare.rickshaw_estimates;")

            # ---- companies ----
            company_id_map: dict[str, int] = {}
            for comp in companies:
                cur.execute(
                    """
                    INSERT INTO transit.bus_companies(
                        external_id, operator_name, operator_name_bn,
                        service_type, current_status, image_url, source_id
                    )
                    VALUES (%(external_id)s, %(operator_name)s, %(operator_name_bn)s,
                            %(service_type)s, %(current_status)s, %(image_url)s, %(source_id)s)
                    RETURNING company_id;
                    """,
                    comp,
                )
                row = cur.fetchone()
                company_id_map[str(comp["external_id"])] = int(row[0])

            # ---- bus_routes (community) ----
            bus_route_id_map: dict[str, int] = {}
            for br in bus_routes:
                cur.execute(
                    """
                    INSERT INTO transit.routes(
                        external_id, source_id, mode, operator_name,
                        operator_name_bn, route_name, origin_name,
                        destination_name, stop_count, live_use, confidence
                    )
                    VALUES (%(external_route_id)s, %(source_id)s, %(mode)s,
                            %(operator_name)s, %(operator_name_bn)s,
                            %(route_name)s, %(origin_name)s,
                            %(destination_name)s, %(stop_count)s,
                            %(live_use)s, %(confidence)s)
                    RETURNING route_id;
                    """,
                    {
                        "external_route_id": br.get("external_route_id"),
                        "source_id": br.get("source_id"),
                        "mode": br.get("mode"),
                        "operator_name": br.get("operator_name"),
                        "operator_name_bn": br.get("operator_name_bn"),
                        "route_name": br.get("route_name"),
                        "origin_name": br.get("origin_name"),
                        "destination_name": br.get("destination_name"),
                        "stop_count": br.get("stop_count"),
                        "live_use": br.get("live_use"),
                        "confidence": br.get("confidence"),
                    },
                )
                rid = int(cur.fetchone()[0])
                bus_route_id_map[str(br["external_route_id"])] = rid

                cur.execute(
                    """
                    INSERT INTO transit.bus_routes(
                        company_id, route_id, start_stop_raw, end_stop_raw,
                        time_text, match_score, match_quality, verified,
                        confidence, source_id
                    )
                    SELECT c.company_id, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    FROM transit.bus_companies c
                    WHERE c.external_id = %s;
                    """,
                    (
                        rid,
                        br.get("origin_name"),
                        br.get("destination_name"),
                        br.get("time_text"),
                        br.get("match_score"),
                        br.get("match_quality"),
                        br.get("verified"),
                        br.get("confidence"),
                        br.get("source_id"),
                        br.get("company_external_id"),
                    ),
                )

            # ---- BRTA routes ----
            brta_route_id_map: dict[str, int] = {}
            for route in routes:
                cur.execute(
                    """
                    INSERT INTO transit.routes(
                        external_id, source_id, mode, operator_name,
                        operator_name_bn, route_code, route_name, route_name_bn,
                        origin_name, destination_name, total_distance_km,
                        stop_count, fare_per_km_tk, minimum_fare_tk,
                        live_use, confidence
                    )
                    VALUES (%(external_id)s, %(source_id)s, %(mode)s,
                            %(operator_name)s, %(operator_name_bn)s,
                            %(route_code)s, %(route_name)s, %(route_name_bn)s,
                            %(origin_name)s, %(destination_name)s,
                            %(total_distance_km)s, %(stop_count)s,
                            %(fare_per_km_tk)s, %(minimum_fare_tk)s,
                            %(live_use)s, %(confidence)s)
                    RETURNING route_id;
                    """,
                    route,
                )
                brta_route_id_map[str(route["external_id"])] = int(cur.fetchone()[0])

            # ---- route_stops ----
            # Resolve place → stop_id mapping by external_id once.
            cur.execute("SELECT stop_id, external_id FROM transit.stops;")
            stop_by_external = {row[1]: row[0] for row in cur.fetchall()}
            cur.execute("SELECT place_id, external_id FROM geo.places;")
            place_by_external = {row[1]: row[0] for row in cur.fetchall()}

            stop_by_place_external: dict[str, int] = {}
            for place_ext, place_id in place_by_external.items():
                # Prefer a verified transit stop if one exists for this place.
                cur.execute(
                    "SELECT stop_id FROM transit.stops WHERE place_id = %s ORDER BY verified DESC, confidence DESC LIMIT 1;",
                    (place_id,),
                )
                row = cur.fetchone()
                if row:
                    stop_by_place_external[place_ext] = int(row[0])

            def insert_route_stop(row: dict[str, object], route_id: int, confidence_default: float):
                place_ext = row.get("external_place_id")
                stop_id = stop_by_place_external.get(place_ext) if place_ext else None
                if stop_id is None:
                    # Synthetic stop row for unknown places so the FK never breaks.
                    cur.execute(
                        """
                        INSERT INTO transit.stops(
                            external_id, source_id, name, name_normalized,
                            mode, latitude, longitude, verified, confidence
                        )
                        VALUES (%s, %s, %s, lower(%s), 'bus', NULL, NULL, FALSE, %s)
                        ON CONFLICT (source_id, external_id, mode) DO UPDATE
                            SET updated_at = now()
                        RETURNING stop_id;
                        """,
                        (
                            place_ext or row.get("stop_name"),
                            row.get("source_id"),
                            row.get("stop_name") or place_ext,
                            row.get("stop_name") or place_ext or "",
                            0.30,
                        ),
                    )
                    stop_id = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO transit.route_stops(
                        route_id, stop_sequence, stop_id,
                        stop_name_snapshot, cumulative_distance_km,
                        segment_distance_km, source_id, confidence
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (route_id, stop_sequence) DO UPDATE SET
                        stop_id = EXCLUDED.stop_id,
                        stop_name_snapshot = EXCLUDED.stop_name_snapshot,
                        cumulative_distance_km = EXCLUDED.cumulative_distance_km,
                        segment_distance_km = EXCLUDED.segment_distance_km,
                        source_id = EXCLUDED.source_id,
                        confidence = EXCLUDED.confidence;
                    """,
                    (
                        route_id,
                        row.get("stop_sequence"),
                        stop_id,
                        row.get("stop_name") or "",
                        row.get("cumulative_distance_km"),
                        row.get("segment_distance_km"),
                        row.get("source_id"),
                        row.get("confidence") or confidence_default,
                    ),
                )

            for stop_row in route_stops:
                rid_ext = str(stop_row.get("route_external_id"))
                rid = brta_route_id_map.get(rid_ext)
                if rid is None:
                    continue
                insert_route_stop(stop_row, rid, 0.95)

            for stop_row in load_bus_service_stops():
                rid_ext = str(stop_row.get("route_external_id"))
                rid = bus_route_id_map.get(rid_ext)
                if rid is None:
                    continue
                insert_route_stop(stop_row, rid, 0.40)

            # ---- fare.route_fares ----
            for fare in fare_segments:
                rid_ext = str(fare.get("route_external_id"))
                rid = brta_route_id_map.get(rid_ext)
                if rid is None:
                    continue
                from_id = stop_by_place_external.get(str(fare.get("from_external_place_id")))
                to_id = stop_by_place_external.get(str(fare.get("to_external_place_id")))
                if from_id is None or to_id is None:
                    continue
                cur.execute(
                    """
                    INSERT INTO fare.route_fares(
                        route_id, from_stop_id, to_stop_id, distance_km, fare_tk,
                        fare_per_km_tk, minimum_fare_tk, calculation,
                        source_id, confidence
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (route_id, from_stop_id, to_stop_id) DO UPDATE SET
                        distance_km = EXCLUDED.distance_km,
                        fare_tk = EXCLUDED.fare_tk,
                        fare_per_km_tk = EXCLUDED.fare_per_km_tk,
                        minimum_fare_tk = EXCLUDED.minimum_fare_tk,
                        calculation = EXCLUDED.calculation,
                        source_id = EXCLUDED.source_id,
                        confidence = EXCLUDED.confidence;
                    """,
                    (
                        rid, from_id, to_id,
                        fare.get("distance_km"), fare.get("fare_tk"),
                        fare.get("fare_per_km_tk"), fare.get("minimum_fare_tk"),
                        fare.get("calculation"), fare.get("source_id"),
                        fare.get("confidence"),
                    ),
                )

            # ---- rickshaw estimates ----
            for est in rickshaw:
                cur.execute(
                    """
                    INSERT INTO fare.rickshaw_estimates(
                        distance_km_bucket, rickshaw_tk, auto_tk, calculation,
                        fare_type, source_id, confidence
                    )
                    VALUES (%(distance_km_bucket)s, %(rickshaw_tk)s, %(auto_tk)s,
                            %(calculation)s, %(fare_type)s, %(source_id)s, %(confidence)s)
                    ON CONFLICT (distance_km_bucket) DO UPDATE SET
                        rickshaw_tk = EXCLUDED.rickshaw_tk,
                        auto_tk = EXCLUDED.auto_tk,
                        calculation = EXCLUDED.calculation,
                        fare_type = EXCLUDED.fare_type,
                        source_id = EXCLUDED.source_id,
                        confidence = EXCLUDED.confidence;
                    """,
                    est,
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

    brta_routes = load_brta_routes()
    brta_stops = load_brta_route_stops()
    fare_segs = load_brta_fare_segments()
    companies, bus_routes = load_bus_companies_and_routes()
    rickshaw = load_rickshaw_estimates()

    if args.csv or not args.db:
        write_processed_csv(
            brta_routes, brta_stops, fare_segs, companies, bus_routes, rickshaw
        )
        print(
            f"Wrote {len(brta_routes)} BRTA routes, {len(brta_stops)} BRTA stops, "
            f"{len(fare_segs)} fare segments, {len(companies)} companies, "
            f"{len(bus_routes)} community routes, {len(rickshaw)} rickshaw buckets."
        )

    if args.db:
        from scripts.pipeline_config import get_pg_dsn
        try:
            dsn = get_pg_dsn()
        except Exception as exc:
            print(f"Skipping database write: {exc}")
            return
        write_to_db(
            brta_routes, brta_stops, fare_segs, companies, bus_routes, rickshaw, dsn
        )
        print("Loaded route / route_stop / fare / rickshaw data into the database.")


if __name__ == "__main__":
    main()
