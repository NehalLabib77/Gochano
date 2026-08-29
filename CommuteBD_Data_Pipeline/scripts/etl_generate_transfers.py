"""Generate ``routing.transfers`` by spatial-joining stops within walking
and rickshaw range. Both directions are written so the graph remains
bidirectional.

Defaults:
    walk    <= 800 m  (4.5 km/h)
    rickshaw <= 2000 m (15 km/h, fare per km from fare.rickshaw_estimates)
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import (  # noqa: E402
    DEFAULT_RICKSHAW_TRANSFER_M,
    DEFAULT_TRANSFER_SPEED_KMH,
    DEFAULT_WALK_TRANSFER_M,
    PATHS,
    RICKSHAW_MIN_TK,
    RICKSHAW_PER_KM_TK,
    ensure_dirs,
)


def _ensure_tables(cur) -> None:
    cur.execute("CREATE SCHEMA IF NOT EXISTS routing;")
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS routing.transfers (
            transfer_id        bigserial PRIMARY KEY,
            from_node_id       bigint NOT NULL REFERENCES routing.nodes(node_id) ON DELETE CASCADE,
            to_node_id         bigint NOT NULL REFERENCES routing.nodes(node_id) ON DELETE CASCADE,
            transfer_mode      text NOT NULL,
            distance_m         numeric(10,2) NOT NULL,
            duration_seconds   integer NOT NULL,
            fare_min_tk        numeric(8,2),
            fare_max_tk        numeric(8,2),
            confidence         numeric(4,3),
            source_id          text,
            created_at         timestamptz NOT NULL DEFAULT now(),
            CHECK (from_node_id <> to_node_id),
            CHECK (transfer_mode IN ('walk','rickshaw','cng','auto'))
        );
        """
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS transfers_from_idx ON routing.transfers(from_node_id, transfer_mode);"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS transfers_to_idx ON routing.transfers(to_node_id, transfer_mode);"
    )


def build_transfers(dsn: str, walk_m: int, rickshaw_m: int):
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg required") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            _ensure_tables(cur)
            cur.execute("TRUNCATE routing.transfers RESTART IDENTITY CASCADE;")

            # Need rickshaw pricing. Build a per-km rate once.
            cur.execute(
                """
                SELECT rickshaw_tk, auto_tk
                FROM fare.rickshaw_estimates
                WHERE rickshaw_tk IS NOT NULL
                ORDER BY distance_km_bucket ASC
                LIMIT 1;
                """
            )
            row = cur.fetchone()
            rickshaw_per_km = float(row[0]) / max(int(row[0]) / RICKSHAW_PER_KM_TK or 1, 1) if row else RICKSHAW_PER_KM_TK
            auto_per_km = (float(row[1]) / max(int(row[0]) / RICKSHAW_PER_KM_TK or 1, 1)) if row and row[1] else 0.0

            cur.execute(
                "SELECT node_id, latitude, longitude FROM routing.nodes WHERE geom IS NOT NULL;"
            )
            nodes = cur.fetchall()

            inserted = 0
            batch: list[dict] = []

            for mode, max_m, speed_kmh, per_km, min_tk in (
                ("walk", walk_m, DEFAULT_TRANSFER_SPEED_KMH, 0.0, 0.0),
                ("rickshaw", rickshaw_m, 15.0, rickshaw_per_km, RICKSHAW_MIN_TK),
            ):
                batch.clear()
                for node_id, lat, lon in nodes:
                    cur.execute(
                        """
                        SELECT n.node_id,
                               ST_Distance(n.geom, %s::geography) AS distance_m
                        FROM routing.nodes n
                        WHERE n.geom IS NOT NULL
                          AND n.node_id <> %s
                          AND ST_DWithin(n.geom, %s::geography, %s);
                        """,
                        (f"SRID=4326;POINT({lon} {lat})", node_id,
                         f"SRID=4326;POINT({lon} {lat})", max_m),
                    )
                    for other_id, distance_m in cur.fetchall():
                        distance_m = float(distance_m)
                        duration = int(round(distance_m / 1000.0 / speed_kmh * 3600.0))
                        fare_min = None
                        fare_max = None
                        if mode == "rickshaw":
                            km = distance_m / 1000.0
                            fare_min = max(round(km * per_km, 2), min_tk)
                            fare_max = round(fare_min * 1.2, 2)
                        batch.append(
                            {
                                "from_node_id": node_id,
                                "to_node_id": int(other_id),
                                "transfer_mode": mode,
                                "distance_m": round(distance_m, 2),
                                "duration_seconds": max(duration, 30),
                                "fare_min_tk": fare_min,
                                "fare_max_tk": fare_max,
                                "confidence": 0.70 if mode == "walk" else 0.50,
                                "source_id": "PIPELINE_TRANSFER_INFERENCE",
                            }
                        )
                if batch:
                    cur.executemany(
                        """
                        INSERT INTO routing.transfers(
                            from_node_id, to_node_id, transfer_mode,
                            distance_m, duration_seconds, fare_min_tk,
                            fare_max_tk, confidence, source_id
                        )
                        VALUES (
                            %(from_node_id)s, %(to_node_id)s, %(transfer_mode)s,
                            %(distance_m)s, %(duration_seconds)s, %(fare_min_tk)s,
                            %(fare_max_tk)s, %(confidence)s, %(source_id)s
                        );
                        """,
                        batch,
                    )
                    inserted += len(batch)
        conn.commit()
    return inserted


def write_processed_csv(transfers: list[dict]) -> None:
    ensure_dirs()
    headers = [
        "from_node_id", "to_node_id", "transfer_mode",
        "distance_m", "duration_seconds", "fare_min_tk", "fare_max_tk",
        "confidence", "source_id",
    ]
    (PATHS.processed / "routing_transfers.csv").write_text(
        "\n".join(
            [",".join(headers)] + [
                ",".join(str(t.get(h) or "") for h in headers) for t in transfers
            ]
        ) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--walk-m", type=int, default=DEFAULT_WALK_TRANSFER_M)
    parser.add_argument("--rickshaw-m", type=int, default=DEFAULT_RICKSHAW_TRANSFER_M)
    args = parser.parse_args()

    from scripts.pipeline_config import get_pg_dsn
    dsn = get_pg_dsn()
    n = build_transfers(dsn, args.walk_m, args.rickshaw_m)
    print(f"Wrote {n} transfers (walk<= {args.walk_m} m, rickshaw<= {args.rickshaw_m} m).")


if __name__ == "__main__":
    main()
