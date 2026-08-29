"""Populate ``transit.metro_edges``, ``transit.railway_routes`` and
``transit.water_routes`` from the official mode-specific CSVs.

Inputs:
    raw/v1_core_csv/metro_lines.csv
    raw/v1_core_csv/metro_edges.csv
    raw/v1_core_csv/metro_stations.csv
    raw/v1_core_csv/railway_stations.csv
    raw/v1_core_csv/train_routes.csv
    raw/v1_core_csv/launch_terminals.csv
    raw/v1_core_csv/launch_routes.csv
    raw/v1_core_csv/launch_route_stops.csv
    raw/v1_core_csv/ferry_terminals.csv
    raw/v1_core_csv/ferry_routes.csv
    raw/v1_core_csv/ferry_route_stops.csv

Outputs (CSV):
    processed/transit_metro_edges.csv
    processed/transit_railway_routes.csv
    processed/transit_water_routes.csv
    processed/transit_water_route_stops.csv

Outputs (DB):
    transit.routes (metro/rail/water routes)
    transit.route_stops
    transit.metro_edges
    transit.railway_stations (refreshed via transport_points)
    transit.water_terminals (refreshed via transport_points)
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


METRO_LINES_CSV = PATHS.raw_csv / "metro_lines.csv"
METRO_EDGES_CSV = PATHS.raw_csv / "metro_edges.csv"
METRO_STATIONS_CSV = PATHS.raw_csv / "metro_stations.csv"

RAILWAY_STATIONS_CSV = PATHS.raw_csv / "railway_stations.csv"
TRAIN_ROUTES_CSV = PATHS.raw_csv / "train_routes.csv"
TRAIN_ROUTE_STOPS_CSV = PATHS.raw_csv / "train_route_stops.csv"

LAUNCH_TERMINALS_CSV = PATHS.raw_csv / "launch_terminals.csv"
LAUNCH_ROUTES_CSV = PATHS.raw_csv / "launch_routes.csv"
LAUNCH_ROUTE_STOPS_CSV = PATHS.raw_csv / "launch_route_stops.csv"

FERRY_TERMINALS_CSV = PATHS.raw_csv / "ferry_terminals.csv"
FERRY_ROUTES_CSV = PATHS.raw_csv / "ferry_routes.csv"
FERRY_ROUTE_STOPS_CSV = PATHS.raw_csv / "ferry_route_stops.csv"


def _norm(v):
    return "" if v is None else str(v).strip()


def _to_float(v):
    if v in (None, "", "None"):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_int(v):
    if v in (None, "", "None"):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# Mode loaders
# ---------------------------------------------------------------------------

def load_metro_edges() -> list[dict[str, object]]:
    rows = load_csv(METRO_EDGES_CSV)
    out: list[dict[str, object]] = []
    for row in rows:
        from_id = _norm(row.get("from_station_id"))
        to_id = _norm(row.get("to_station_id"))
        line_id = _norm(row.get("line_id"))
        if not (from_id and to_id and line_id):
            continue
        out.append(
            {
                "external_line_id": line_id,
                "from_station_external_id": from_id,
                "to_station_external_id": to_id,
                "distance_km": _to_float(row.get("distance_km")),
                "duration_min": _to_float(row.get("duration_min")),
                "fare_min_tk": _to_float(row.get("fare_min_tk")),
                "fare_max_tk": _to_float(row.get("fare_max_tk")),
                "confidence": 0.95,
                "source_id": _norm(row.get("source_id")) or "SRC_BRTA_METRO_FARES",
            }
        )
    return out


def load_train_routes_and_stops() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    routes = load_csv(TRAIN_ROUTES_CSV)
    stops = load_csv(TRAIN_ROUTE_STOPS_CSV)

    out_routes: list[dict[str, object]] = []
    for row in routes:
        rid = _norm(row.get("route_id"))
        if not rid:
            continue
        out_routes.append(
            {
                "external_id": rid,
                "mode": "rail",
                "operator_name": _norm(row.get("operator_name_en")) or "Bangladesh Railway",
                "operator_name_bn": _norm(row.get("operator_name_bn")) or None,
                "route_name": _norm(row.get("route_name_en")) or None,
                "route_name_bn": _norm(row.get("route_name_bn")) or None,
                "origin_name": _norm(row.get("origin_name_en")) or None,
                "destination_name": _norm(row.get("destination_name_en")) or None,
                "total_distance_km": _to_float(row.get("total_distance_km")),
                "stop_count": _to_int(row.get("stop_count")),
                "confidence": 0.90,
                "source_id": _norm(row.get("source_id")) or "SRC_BD_RAILWAY",
            }
        )

    out_stops: list[dict[str, object]] = []
    for row in stops:
        rid = _norm(row.get("route_id"))
        seq = _to_int(row.get("stop_sequence"))
        if not rid or seq is None:
            continue
        out_stops.append(
            {
                "route_external_id": rid,
                "stop_sequence": seq,
                "external_place_id": _norm(row.get("station_id")) or _norm(row.get("place_id")) or None,
                "stop_name": _norm(row.get("station_name_en")) or _norm(row.get("stop_name_en")) or None,
                "cumulative_distance_km": _to_float(row.get("cumulative_distance_km")),
                "segment_distance_km": _to_float(row.get("segment_distance_km")),
                "source_id": _norm(row.get("source_id")) or "SRC_BD_RAILWAY",
                "confidence": 0.85,
            }
        )
    return out_routes, out_stops


def load_water_routes() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Returns (routes, stops) for both launch and ferry."""
    routes: list[dict[str, object]] = []
    stops: list[dict[str, object]] = []

    for kind, routes_csv, stops_csv in (
        ("launch", LAUNCH_ROUTES_CSV, LAUNCH_ROUTE_STOPS_CSV),
        ("ferry", FERRY_ROUTES_CSV, FERRY_ROUTE_STOPS_CSV),
    ):
        for row in load_csv(routes_csv):
            rid = _norm(row.get("route_id"))
            if not rid:
                continue
            routes.append(
                {
                    "external_id": rid,
                    "mode": kind,
                    "operator_name": _norm(row.get("operator_name_en")) or kind.title(),
                    "operator_name_bn": _norm(row.get("operator_name_bn")) or None,
                    "route_name": _norm(row.get("route_name_en")) or None,
                    "route_name_bn": _norm(row.get("route_name_bn")) or None,
                    "origin_name": _norm(row.get("origin_terminal_en")) or None,
                    "destination_name": _norm(row.get("destination_terminal_en")) or None,
                    "total_distance_km": _to_float(row.get("distance_km")),
                    "stop_count": _to_int(row.get("stop_count")),
                    "fare_min_tk": _to_float(row.get("fare_min_tk")),
                    "fare_max_tk": _to_float(row.get("fare_max_tk")),
                    "confidence": 0.85 if kind == "launch" else 0.80,
                    "source_id": _norm(row.get("source_id"))
                        or ("SRC_LAUNCH_GHAT_LOCATIONS" if kind == "launch" else "SRC_FERRY_GHAT_LOCATIONS"),
                }
            )

        for row in load_csv(stops_csv):
            rid = _norm(row.get("route_id"))
            seq = _to_int(row.get("stop_sequence"))
            if not rid or seq is None:
                continue
            stops.append(
                {
                    "route_external_id": rid,
                    "stop_sequence": seq,
                    "external_place_id": _norm(row.get("terminal_id")) or _norm(row.get("place_id")) or None,
                    "stop_name": _norm(row.get("terminal_name_en")) or _norm(row.get("stop_name_en")) or None,
                    "cumulative_distance_km": None,
                    "segment_distance_km": _to_float(row.get("segment_distance_km")),
                    "source_id": _norm(row.get("source_id"))
                        or ("SRC_LAUNCH_GHAT_LOCATIONS" if kind == "launch" else "SRC_FERRY_GHAT_LOCATIONS"),
                    "confidence": 0.75 if kind == "launch" else 0.70,
                }
            )
    return routes, stops


# ---------------------------------------------------------------------------
# CSV writers
# ---------------------------------------------------------------------------

def _csv_line(values):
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
    metro_edges: list[dict[str, object]],
    rail_routes: list[dict[str, object]],
    rail_stops: list[dict[str, object]],
    water_routes: list[dict[str, object]],
    water_stops: list[dict[str, object]],
) -> None:
    ensure_dirs()
    headers_metro = [
        "external_line_id", "from_station_external_id", "to_station_external_id",
        "distance_km", "duration_min", "fare_min_tk", "fare_max_tk",
        "source_id", "confidence",
    ]
    (PATHS.processed / "transit_metro_edges.csv").write_text(
        "\n".join([",".join(headers_metro)] + [
            _csv_line([r.get(h) for h in headers_metro]) for r in metro_edges
        ]) + "\n", encoding="utf-8"
    )

    headers_rail = [
        "external_id", "mode", "operator_name", "operator_name_bn",
        "route_name", "origin_name", "destination_name",
        "total_distance_km", "stop_count", "source_id", "confidence",
    ]
    (PATHS.processed / "transit_railway_routes.csv").write_text(
        "\n".join([",".join(headers_rail)] + [
            _csv_line([r.get(h) for h in headers_rail]) for r in rail_routes
        ]) + "\n", encoding="utf-8"
    )

    headers_stops = [
        "route_external_id", "stop_sequence", "external_place_id",
        "stop_name", "cumulative_distance_km", "segment_distance_km",
        "source_id", "confidence",
    ]
    (PATHS.processed / "transit_railway_route_stops.csv").write_text(
        "\n".join([",".join(headers_stops)] + [
            _csv_line([r.get(h) for h in headers_stops]) for r in rail_stops
        ]) + "\n", encoding="utf-8"
    )

    headers_water = headers_rail + ["fare_min_tk", "fare_max_tk"]
    (PATHS.processed / "transit_water_routes.csv").write_text(
        "\n".join([",".join(headers_water)] + [
            _csv_line([r.get(h) for h in headers_water]) for r in water_routes
        ]) + "\n", encoding="utf-8"
    )
    (PATHS.processed / "transit_water_route_stops.csv").write_text(
        "\n".join([",".join(headers_stops)] + [
            _csv_line([r.get(h) for h in headers_stops]) for r in water_stops
        ]) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Database writer
# ---------------------------------------------------------------------------

def write_to_db(
    metro_edges: list[dict[str, object]],
    rail_routes: list[dict[str, object]],
    rail_stops: list[dict[str, object]],
    water_routes: list[dict[str, object]],
    water_stops: list[dict[str, object]],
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
                CREATE TABLE IF NOT EXISTS transit.metro_edges (
                    metro_edge_id          bigserial PRIMARY KEY,
                    line_id                bigint REFERENCES transit.routes(route_id) ON DELETE CASCADE,
                    external_line_id       text NOT NULL,
                    from_stop_id           bigint REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
                    to_stop_id             bigint REFERENCES transit.stops(stop_id) ON DELETE CASCADE,
                    distance_km            numeric(8,3),
                    duration_min           numeric(6,2),
                    fare_min_tk            numeric(8,2),
                    fare_max_tk            numeric(8,2),
                    confidence             numeric(4,3) NOT NULL DEFAULT 0.95,
                    source_id              text
                );
                """
            )

            cur.execute("TRUNCATE transit.metro_edges RESTART IDENTITY CASCADE;")

            # ---- railway routes ----
            rail_route_id_map: dict[str, int] = {}
            for route in rail_routes:
                cur.execute(
                    """
                    INSERT INTO transit.routes(
                        external_id, source_id, mode, operator_name, operator_name_bn,
                        route_name, route_name_bn, origin_name, destination_name,
                        total_distance_km, stop_count, confidence
                    )
                    VALUES (%(external_id)s, %(source_id)s, %(mode)s,
                            %(operator_name)s, %(operator_name_bn)s,
                            %(route_name)s, %(route_name_bn)s,
                            %(origin_name)s, %(destination_name)s,
                            %(total_distance_km)s, %(stop_count)s, %(confidence)s)
                    ON CONFLICT (source_id, external_id, mode) DO UPDATE SET
                        operator_name = EXCLUDED.operator_name,
                        route_name = EXCLUDED.route_name,
                        origin_name = EXCLUDED.origin_name,
                        destination_name = EXCLUDED.destination_name,
                        total_distance_km = EXCLUDED.total_distance_km,
                        stop_count = EXCLUDED.stop_count,
                        confidence = EXCLUDED.confidence,
                        updated_at = now()
                    RETURNING route_id;
                    """,
                    route,
                )
                rail_route_id_map[str(route["external_id"])] = int(cur.fetchone()[0])

            # ---- water routes ----
            water_route_id_map: dict[str, int] = {}
            for route in water_routes:
                cur.execute(
                    """
                    INSERT INTO transit.routes(
                        external_id, source_id, mode, operator_name, operator_name_bn,
                        route_name, route_name_bn, origin_name, destination_name,
                        total_distance_km, stop_count, confidence
                    )
                    VALUES (%(external_id)s, %(source_id)s, %(mode)s,
                            %(operator_name)s, %(operator_name_bn)s,
                            %(route_name)s, %(route_name_bn)s,
                            %(origin_name)s, %(destination_name)s,
                            %(total_distance_km)s, %(stop_count)s, %(confidence)s)
                    ON CONFLICT (source_id, external_id, mode) DO UPDATE SET
                        operator_name = EXCLUDED.operator_name,
                        route_name = EXCLUDED.route_name,
                        origin_name = EXCLUDED.origin_name,
                        destination_name = EXCLUDED.destination_name,
                        total_distance_km = EXCLUDED.total_distance_km,
                        stop_count = EXCLUDED.stop_count,
                        confidence = EXCLUDED.confidence,
                        updated_at = now()
                    RETURNING route_id;
                    """,
                    route,
                )
                water_route_id_map[str(route["external_id"])] = int(cur.fetchone()[0])

            # ---- resolve stop ids ----
            cur.execute("SELECT stop_id, external_id FROM transit.stops;")
            stop_by_external = {row[1]: row[0] for row in cur.fetchall()}
            cur.execute("SELECT place_id, external_id FROM geo.places;")
            place_by_external = {row[1]: row[0] for row in cur.fetchall()}

            stop_by_place: dict[str, int] = {}
            for place_ext, place_id in place_by_external.items():
                cur.execute(
                    "SELECT stop_id FROM transit.stops WHERE place_id = %s ORDER BY verified DESC, confidence DESC LIMIT 1;",
                    (place_id,),
                )
                row = cur.fetchone()
                if row:
                    stop_by_place[place_ext] = int(row[0])

            def _resolve_stop_id(place_ext: str | None) -> int | None:
                if not place_ext:
                    return None
                if place_ext in stop_by_place:
                    return stop_by_place[place_ext]
                # Maybe external_id maps directly to a stop.
                if place_ext in stop_by_external:
                    return stop_by_external[place_ext]
                return None

            # ---- railway + water route_stops ----
            def _insert_route_stop(row: dict[str, object], route_id: int) -> bool:
                stop_id = _resolve_stop_id(str(row.get("external_place_id")))
                if stop_id is None:
                    return False
                cur.execute(
                    """
                    INSERT INTO transit.route_stops(
                        route_id, stop_sequence, stop_id, stop_name_snapshot,
                        cumulative_distance_km, segment_distance_km,
                        source_id, confidence
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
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
                        row.get("confidence"),
                    ),
                )
                return True

            for stop in rail_stops:
                rid = rail_route_id_map.get(str(stop.get("route_external_id")))
                if rid is None:
                    continue
                _insert_route_stop(stop, rid)
            for stop in water_stops:
                rid = water_route_id_map.get(str(stop.get("route_external_id")))
                if rid is None:
                    continue
                _insert_route_stop(stop, rid)

            # ---- metro_edges ----
            # Resolve line_id by external_id + mode='metro'.
            for edge in metro_edges:
                from_id = _resolve_stop_id(str(edge.get("from_station_external_id")))
                to_id = _resolve_stop_id(str(edge.get("to_station_external_id")))
                cur.execute(
                    """
                    INSERT INTO transit.routes(
                        external_id, source_id, mode, operator_name,
                        route_name, confidence
                    )
                    VALUES (%(external_line_id)s, %(source_id)s, 'metro',
                            'Metro Rail', %(external_line_id)s, 0.95)
                    ON CONFLICT (source_id, external_id, mode) DO UPDATE SET
                        updated_at = now()
                    RETURNING route_id;
                    """,
                    edge,
                )
                line_route_id = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO transit.metro_edges(
                        line_id, external_line_id, from_stop_id, to_stop_id,
                        distance_km, duration_min, fare_min_tk, fare_max_tk,
                        confidence, source_id
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s);
                    """,
                    (
                        line_route_id,
                        edge.get("external_line_id"),
                        from_id,
                        to_id,
                        edge.get("distance_km"),
                        edge.get("duration_min"),
                        edge.get("fare_min_tk"),
                        edge.get("fare_max_tk"),
                        edge.get("confidence"),
                        edge.get("source_id"),
                    ),
                )

            # If both endpoints were unresolved, drop the row.
            cur.execute(
                "DELETE FROM transit.metro_edges WHERE from_stop_id IS NULL OR to_stop_id IS NULL;"
            )
        conn.commit()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true")
    parser.add_argument("--db", action="store_true")
    args = parser.parse_args()

    metro_edges = load_metro_edges()
    rail_routes, rail_stops = load_train_routes_and_stops()
    water_routes, water_stops = load_water_routes()

    if args.csv or not args.db:
        write_processed_csv(
            metro_edges, rail_routes, rail_stops, water_routes, water_stops
        )
        print(
            f"Wrote {len(metro_edges)} metro edges, {len(rail_routes)} rail routes "
            f"({len(rail_stops)} stops), {len(water_routes)} water routes "
            f"({len(water_stops)} stops)."
        )

    if args.db:
        from scripts.pipeline_config import get_pg_dsn
        try:
            dsn = get_pg_dsn()
        except Exception as exc:
            print(f"Skipping database write: {exc}")
            return
        write_to_db(
            metro_edges, rail_routes, rail_stops, water_routes, water_stops, dsn
        )
        print("Loaded metro / railway / water route data into the database.")


if __name__ == "__main__":
    main()
