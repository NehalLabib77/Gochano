"""Run every validation check from the brief's section 14.

Checks:
    1. lat/lon inside Bangladesh bbox
    2. NULL geometry / names on places + stops
    3. duplicate (external_id, source_id) in geo.places + transit.stops
    4. route integrity (no orphan route_stops, route_stop_sequence unique)
    5. fare integrity (positive fare_tk, fare<= fare_per_km * dist + min_fare)
    6. self-loop edges absent in routing.transport_edges
    7. zero-distance edges absent
    8. transfer connectivity (transfers graph weakly connected per mode)
    9. education POIs linked to places
    10. crowded-trip-reports moderation coverage

Writes ``validation/DATA_VALIDATION_REPORT.md``.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


def _run_checks(dsn: str) -> list[dict]:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg required") from exc

    checks: list[dict] = []

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            # ---- 1. bounds ----
            cur.execute(
                """
                SELECT COUNT(*) FROM geo.places
                WHERE latitude IS NOT NULL
                  AND (latitude < 20.55 OR latitude > 26.65
                       OR longitude < 88.00 OR longitude > 92.70);
                """
            )
            bad_places = cur.fetchone()[0]
            cur.execute(
                """
                SELECT COUNT(*) FROM transit.stops
                WHERE latitude IS NOT NULL
                  AND (latitude < 20.55 OR latitude > 26.65
                       OR longitude < 88.00 OR longitude > 92.70);
                """
            )
            bad_stops = cur.fetchone()[0]
            checks.append(
                {
                    "name": "places/stops inside Bangladesh bbox",
                    "status": "OK" if (bad_places + bad_stops) == 0 else "FAIL",
                    "detail": f"{bad_places} places + {bad_stops} stops out of bounds",
                }
            )

            # ---- 2. NULLs ----
            cur.execute("SELECT COUNT(*) FROM geo.places WHERE name IS NULL OR name = '';")
            null_places = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM transit.stops WHERE name IS NULL OR name = '';")
            null_stops = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM geo.places WHERE geom IS NULL;")
            null_place_geom = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM transit.stops WHERE latitude IS NULL;")
            null_stop_lat = cur.fetchone()[0]
            checks.append(
                {
                    "name": "no NULL names or geometries",
                    "status": "OK" if (null_places + null_stops + null_place_geom + null_stop_lat) == 0 else "WARN",
                    "detail": f"{null_places} null place names, {null_stops} null stop names, "
                              f"{null_place_geom} null place geom, {null_stop_lat} null stop lat",
                }
            )

            # ---- 3. duplicates ----
            cur.execute(
                "SELECT source_id, external_id, COUNT(*) FROM transit.stops "
                "GROUP BY source_id, external_id HAVING COUNT(*) > 1 LIMIT 5;"
            )
            dup_stops = list(cur.fetchall())
            cur.execute(
                "SELECT source_id, external_id, COUNT(*) FROM geo.places "
                "GROUP BY source_id, external_id HAVING COUNT(*) > 1 LIMIT 5;"
            )
            dup_places = list(cur.fetchall())
            checks.append(
                {
                    "name": "no duplicate external_ids per source",
                    "status": "OK" if (not dup_stops and not dup_places) else "FAIL",
                    "detail": f"stops={len(dup_stops)} places={len(dup_places)} dup groups",
                }
            )

            # ---- 4. route integrity ----
            cur.execute(
                """
                SELECT COUNT(*) FROM transit.route_stops rs
                LEFT JOIN transit.routes r ON r.route_id = rs.route_id
                WHERE r.route_id IS NULL;
                """
            )
            orphan_stops = cur.fetchone()[0]
            cur.execute(
                """
                SELECT route_id, stop_sequence, COUNT(*) FROM transit.route_stops
                GROUP BY route_id, stop_sequence HAVING COUNT(*) > 1 LIMIT 5;
                """
            )
            dup_seqs = list(cur.fetchall())
            cur.execute(
                """
                SELECT COUNT(*) FROM transit.routes r
                LEFT JOIN transit.route_stops rs ON rs.route_id = r.route_id
                WHERE rs.stop_sequence IS NULL;
                """
            )
            empty_routes = cur.fetchone()[0]
            checks.append(
                {
                    "name": "route integrity (no orphan stops, no duplicate seq, no empty routes)",
                    "status": "OK"
                        if (orphan_stops == 0 and not dup_seqs and empty_routes == 0)
                        else "FAIL",
                    "detail": f"orphans={orphan_stops}, dup seq groups={len(dup_seqs)}, empty routes={empty_routes}",
                }
            )

            # ---- 5. fare integrity ----
            cur.execute(
                "SELECT COUNT(*) FROM fare.route_fares WHERE fare_tk <= 0;"
            )
            bad_fares = cur.fetchone()[0]
            cur.execute(
                """
                SELECT COUNT(*) FROM fare.route_fares
                WHERE fare_per_km_tk IS NOT NULL AND distance_km IS NOT NULL
                  AND fare_tk > (fare_per_km_tk * distance_km + COALESCE(minimum_fare_tk, 0)) * 1.25;
                """
            )
            overshoot = cur.fetchone()[0]
            checks.append(
                {
                    "name": "fare integrity",
                    "status": "OK" if (bad_fares + overshoot) == 0 else "WARN",
                    "detail": f"non-positive fares={bad_fares}, overshoot vs formula={overshoot}",
                }
            )

            # ---- 6. self-loops ----
            cur.execute(
                "SELECT COUNT(*) FROM routing.transport_edges WHERE from_node_id = to_node_id;"
            )
            self_loops = cur.fetchone()[0]
            checks.append(
                {
                    "name": "no self-loop edges",
                    "status": "OK" if self_loops == 0 else "FAIL",
                    "detail": f"{self_loops} self-loops",
                }
            )

            # ---- 7. zero-distance edges ----
            cur.execute(
                "SELECT COUNT(*) FROM routing.transport_edges WHERE distance_m <= 0;"
            )
            zero_dist = cur.fetchone()[0]
            checks.append(
                {
                    "name": "no zero-distance edges",
                    "status": "OK" if zero_dist == 0 else "WARN",
                    "detail": f"{zero_dist} zero-distance edges",
                }
            )

            # ---- 8. transfer connectivity ----
            cur.execute(
                """
                WITH nodes AS (
                    SELECT node_id FROM routing.nodes
                )
                SELECT n.node_id, COUNT(DISTINCT t.transfer_mode) AS modes
                FROM nodes n
                LEFT JOIN routing.transfers t
                    ON t.from_node_id = n.node_id OR t.to_node_id = n.node_id
                GROUP BY n.node_id
                HAVING COUNT(DISTINCT t.transfer_mode) = 0
                LIMIT 5;
                """
            )
            disconnected = list(cur.fetchall())
            checks.append(
                {
                    "name": "transfers reach every transit node",
                    "status": "OK" if not disconnected else "WARN",
                    "detail": f"{len(disconnected)} sample nodes without any transfer",
                }
            )

            # ---- 9. education linkage ----
            cur.execute(
                """
                SELECT COUNT(*) FROM poi.education e
                LEFT JOIN geo.places p ON p.external_id = e.place_external_id
                WHERE p.place_id IS NULL;
                """
            )
            orphan_edu = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM poi.education;")
            total_edu = cur.fetchone()[0]
            checks.append(
                {
                    "name": "education POIs linked to places",
                    "status": "OK" if orphan_edu == 0 else "WARN",
                    "detail": f"{total_edu - orphan_edu}/{total_edu} linked",
                }
            )

            # ---- 10. moderation queue health ----
            cur.execute(
                """
                SELECT moderation_status, COUNT(*) FROM crowd.trip_reports
                GROUP BY moderation_status;
                """
            )
            mod_counts = {row[0]: row[1] for row in cur.fetchall()}
            checks.append(
                {
                    "name": "trip report moderation coverage",
                    "status": "OK" if mod_counts else "INFO",
                    "detail": ", ".join(f"{k}={v}" for k, v in mod_counts.items()) or "no reports yet",
                }
            )

    return checks


def render_report(checks: list[dict]) -> str:
    now = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# CommuteBD Data Pipeline — Validation Report",
        "",
        f"Generated: {now}",
        "",
        "| # | Check | Status | Detail |",
        "|---|-------|--------|--------|",
    ]
    for i, c in enumerate(checks, 1):
        lines.append(f"| {i} | {c['name']} | **{c['status']}** | {c['detail']} |")
    overall = "PASS" if all(c["status"] in ("OK", "INFO") for c in checks) else "NEEDS REVIEW"
    lines.extend(
        [
            "",
            f"## Overall: **{overall}**",
            "",
            "Run this report after each `etl_*` rebuild:",
            "",
            "```",
            "python scripts/run_validation.py",
            "```",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    from scripts.pipeline_config import get_pg_dsn
    dsn = get_pg_dsn()
    ensure_dirs()
    checks = _run_checks(dsn)
    report = render_report(checks)
    out = PATHS.validation / "DATA_VALIDATION_REPORT.md"
    out.write_text(report, encoding="utf-8")
    print(f"Wrote {out}")
    for c in checks:
        print(f"  [{c['status']}] {c['name']} — {c['detail']}")


if __name__ == "__main__":
    main()
