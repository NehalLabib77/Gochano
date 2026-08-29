"""Generate ``routing.transport_edges`` from ``transit.route_stops``.

For every ordered pair (stop N, stop N+1) per route we create:
    routing.transport_edges(
        from_node_id, to_node_id, mode, distance_m, duration_seconds,
        fare_min_tk, fare_max_tk, confidence, geom LineString, source_id
    )

The geometry is a simple 2-point line connecting the two stops; routing
engines will follow this skeleton and overlay it onto OSRM for road-bus
paths.

Mode-aware speeds (km/h):
    bus      22  (city avg with stops)
    metro    32
    rail     45
    launch   18
    ferry    12
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path
from typing import Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


MODE_SPEEDS_KMH = {
    "bus": 22.0,
    "metro": 32.0,
    "rail": 45.0,
    "launch": 18.0,
    "ferry": 12.0,
}


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return 0.0
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def build_edges_from_db(dsn: str) -> Iterator[dict]:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg is required.") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE SCHEMA IF NOT EXISTS routing;
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS routing.transport_edges (
                    edge_id          bigserial PRIMARY KEY,
                    from_node_id     bigint NOT NULL REFERENCES routing.nodes(node_id) ON DELETE CASCADE,
                    to_node_id       bigint NOT NULL REFERENCES routing.nodes(node_id) ON DELETE CASCADE,
                    route_id         bigint REFERENCES transit.routes(route_id) ON DELETE CASCADE,
                    mode             text NOT NULL,
                    distance_m       numeric(10,2),
                    duration_seconds integer,
                    fare_min_tk      numeric(8,2),
                    fare_max_tk      numeric(8,2),
                    confidence       numeric(4,3),
                    active           boolean NOT NULL DEFAULT TRUE,
                    geom             geography(LineString,4326),
                    source_id        text,
                    created_at       timestamptz NOT NULL DEFAULT now(),
                    CHECK (from_node_id <> to_node_id)
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS transport_edges_from_idx ON routing.transport_edges(from_node_id);")
            cur.execute("CREATE INDEX IF NOT EXISTS transport_edges_to_idx ON routing.transport_edges(to_node_id);")
            cur.execute("CREATE INDEX IF NOT EXISTS transport_edges_geom_idx ON routing.transport_edges USING GIST(geom);")
            cur.execute("CREATE INDEX IF NOT EXISTS transport_edges_mode_idx ON routing.transport_edges(mode);")

            cur.execute("TRUNCATE routing.transport_edges RESTART IDENTITY CASCADE;")

            cur.execute(
                """
                SELECT r.route_id, r.mode, r.source_id, r.confidence,
                       r.fare_per_km_tk, r.minimum_fare_tk, rs.stop_sequence,
                       s.latitude, s.longitude, s.stop_id
                FROM transit.routes r
                JOIN transit.route_stops rs ON rs.route_id = r.route_id
                JOIN transit.stops s ON s.stop_id = rs.stop_id
                WHERE r.mode IN ('bus','metro','rail','launch','ferry')
                ORDER BY r.route_id, rs.stop_sequence;
                """
            )

            previous_per_route: dict[int, dict] = {}
            inserted = 0

            for row in cur.fetchall():
                (
                    route_id, mode, source_id, route_confidence,
                    fare_per_km, min_fare, sequence,
                    latitude, longitude, stop_id,
                ) = row

                node_id = _ensure_node(cur, stop_id, mode, latitude, longitude)

                prev = previous_per_route.get(route_id)
                if prev is not None:
                    yield _build_edge(
                        from_node=prev["node_id"],
                        to_node=node_id,
                        mode=mode,
                        source_id=source_id,
                        route_confidence=route_confidence,
                        fare_per_km_tk=fare_per_km,
                        minimum_fare_tk=min_fare,
                        from_lat=prev["latitude"],
                        from_lon=prev["longitude"],
                        to_lat=latitude,
                        to_lon=longitude,
                    )

                previous_per_route[route_id] = {
                    "node_id": node_id,
                    "latitude": latitude,
                    "longitude": longitude,
                }

            # Insert nothing on DB side: caller uses generator to write CSV/DB.
            _ = inserted  # silence linter


def _ensure_node(cur, stop_id: int, mode: str, latitude, longitude) -> int:
    cur.execute(
        "SELECT node_id FROM routing.nodes WHERE stop_id = %s;",
        (stop_id,),
    )
    row = cur.fetchone()
    if row:
        return int(row[0])
    cur.execute(
        """
        INSERT INTO routing.nodes(
            node_kind, stop_id, mode, latitude, longitude, geom, source_id
        )
        VALUES (
            'transit', %s, %s, %s, %s,
            CASE WHEN %s IS NULL OR %s IS NULL THEN NULL
                 ELSE ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
            END,
            (SELECT source_id FROM transit.stops WHERE stop_id = %s)
        )
        RETURNING node_id;
        """,
        (
            stop_id, mode, latitude, longitude,
            latitude, longitude, longitude, latitude,
            stop_id,
        ),
    )
    return int(cur.fetchone()[0])


def _build_edge(
    *, from_node, to_node, mode, source_id, route_confidence,
    fare_per_km_tk, minimum_fare_tk, from_lat, from_lon, to_lat, to_lon,
) -> dict:
    distance_km = haversine_km(from_lat, from_lon, to_lat, to_lon)
    distance_m = distance_km * 1000.0
    speed = MODE_SPEEDS_KMH.get(mode, 20.0)
    duration_seconds = int(round(distance_km / speed * 3600.0)) if distance_km > 0 else 60

    fare_min_tk = None
    fare_max_tk = None
    if fare_per_km_tk is not None:
        fare_min_tk = round(distance_km * float(fare_per_km_tk), 2)
        if minimum_fare_tk is not None and fare_min_tk < float(minimum_fare_tk):
            fare_min_tk = float(minimum_fare_tk)
        fare_max_tk = round(fare_min_tk * 1.20, 2) if fare_min_tk is not None else None

    wkt = f"LINESTRING({from_lon} {from_lat}, {to_lon} {to_lat})"
    return {
        "from_node_id": from_node,
        "to_node_id": to_node,
        "mode": mode,
        "distance_m": round(distance_m, 2),
        "duration_seconds": duration_seconds,
        "fare_min_tk": fare_min_tk,
        "fare_max_tk": fare_max_tk,
        "confidence": route_confidence or 0.5,
        "source_id": source_id,
        "geom_wkt": wkt,
    }


def write_processed_csv(edges: list[dict]) -> None:
    ensure_dirs()
    headers = [
        "from_node_id", "to_node_id", "mode",
        "distance_m", "duration_seconds",
        "fare_min_tk", "fare_max_tk", "confidence", "source_id",
    ]
    (PATHS.processed / "routing_transport_edges.csv").write_text(
        "\n".join(
            [",".join(headers)] + [
                ",".join(str(edge.get(h) or "") for h in headers) for edge in edges
            ]
        ) + "\n",
        encoding="utf-8",
    )


def write_to_db(edges: list[dict], dsn: str) -> None:
    if not edges:
        return
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg required") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO routing.transport_edges(
                    from_node_id, to_node_id, mode, distance_m,
                    duration_seconds, fare_min_tk, fare_max_tk,
                    confidence, geom, source_id
                )
                VALUES (
                    %(from_node_id)s, %(to_node_id)s, %(mode)s, %(distance_m)s,
                    %(duration_seconds)s, %(fare_min_tk)s, %(fare_max_tk)s,
                    %(confidence)s, ST_GeogFromText(%(geom_wkt)s), %(source_id)s
                );
                """,
                edges,
            )
        conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true")
    parser.add_argument("--db", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="Optional edge cap for sampling.")
    args = parser.parse_args()

    from scripts.pipeline_config import get_pg_dsn
    dsn = get_pg_dsn()

    edges: list[dict] = []
    for edge in build_edges_from_db(dsn):
        if args.limit and len(edges) >= args.limit:
            break
        edges.append(edge)

    if args.csv or not args.db:
        write_processed_csv(edges)
        print(f"Wrote {len(edges)} transport edges.")
    if args.db:
        write_to_db(edges, dsn)
        print(f"Loaded {len(edges)} transport edges into the database.")


if __name__ == "__main__":
    main()
