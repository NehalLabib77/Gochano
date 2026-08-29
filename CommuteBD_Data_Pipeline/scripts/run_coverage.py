"""Refresh ``fare.coverage_stats`` materialized view and emit
``validation/coverage_stats.md`` with district + division rollups.

Run after every full ETL rebuild:
    python scripts/run_coverage.py
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs  # noqa: E402


def refresh_view(cur) -> None:
    cur.execute("CREATE SCHEMA IF NOT EXISTS fare;")
    cur.execute(
        """
        CREATE MATERIALIZED VIEW IF NOT EXISTS fare.coverage_stats AS
        SELECT
            COALESCE(p.division_en, 'Unknown') AS division,
            COALESCE(p.district_en, 'Unknown') AS district,
            COUNT(DISTINCT s.stop_id) FILTER (WHERE s.mode = 'bus')      AS bus_stops,
            COUNT(DISTINCT s.stop_id) FILTER (WHERE s.mode = 'metro')    AS metro_stops,
            COUNT(DISTINCT s.stop_id) FILTER (WHERE s.mode = 'rail')     AS rail_stops,
            COUNT(DISTINCT s.stop_id) FILTER (WHERE s.mode IN ('launch','ferry')) AS water_terminals,
            COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'bus')    AS bus_routes,
            COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'metro')  AS metro_routes,
            COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode = 'rail')   AS rail_routes,
            COUNT(DISTINCT r.route_id) FILTER (WHERE r.mode IN ('launch','ferry')) AS water_routes,
            COUNT(DISTINCT e.poi_id)                                    AS education_pois,
            ROUND(AVG(p.confidence)::numeric, 3)                        AS avg_place_confidence,
            MAX(p.updated_at)                                           AS last_updated
        FROM geo.places p
        LEFT JOIN transit.stops s ON s.place_id = p.place_id
        LEFT JOIN transit.routes r
            ON r.origin_name = p.name_en
            OR r.destination_name = p.name_en
        LEFT JOIN poi.education e ON e.place_external_id = p.external_id
        GROUP BY COALESCE(p.division_en, 'Unknown'),
                 COALESCE(p.district_en, 'Unknown');
        """
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS coverage_stats_pk "
        "ON fare.coverage_stats(division, district);"
    )
    cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY fare.coverage_stats;")


def fetch_rows(cur) -> tuple[list[dict], list[dict]]:
    cur.execute(
        """
        SELECT division,
               SUM(bus_stops) AS bus_stops,
               SUM(metro_stops) AS metro_stops,
               SUM(rail_stops) AS rail_stops,
               SUM(water_terminals) AS water_terminals,
               SUM(bus_routes) AS bus_routes,
               SUM(metro_routes) AS metro_routes,
               SUM(rail_routes) AS rail_routes,
               SUM(water_routes) AS water_routes,
               SUM(education_pois) AS education_pois
        FROM fare.coverage_stats
        GROUP BY division
        ORDER BY division;
        """
    )
    division_rows = [
        {
            "division": row[0],
            "bus_stops": int(row[1] or 0),
            "metro_stops": int(row[2] or 0),
            "rail_stops": int(row[3] or 0),
            "water_terminals": int(row[4] or 0),
            "bus_routes": int(row[5] or 0),
            "metro_routes": int(row[6] or 0),
            "rail_routes": int(row[7] or 0),
            "water_routes": int(row[8] or 0),
            "education_pois": int(row[9] or 0),
        }
        for row in cur.fetchall()
    ]

    cur.execute(
        """
        SELECT division, district, bus_stops, metro_stops, rail_stops,
               water_terminals, bus_routes, metro_routes, rail_routes,
               water_routes, education_pois, avg_place_confidence
        FROM fare.coverage_stats
        ORDER BY division, district;
        """
    )
    district_rows = [
        {
            "division": row[0],
            "district": row[1],
            "bus_stops": int(row[2] or 0),
            "metro_stops": int(row[3] or 0),
            "rail_stops": int(row[4] or 0),
            "water_terminals": int(row[5] or 0),
            "bus_routes": int(row[6] or 0),
            "metro_routes": int(row[7] or 0),
            "rail_routes": int(row[8] or 0),
            "water_routes": int(row[9] or 0),
            "education_pois": int(row[10] or 0),
            "avg_confidence": float(row[11] or 0),
        }
        for row in cur.fetchall()
    ]
    return division_rows, district_rows


def render_markdown(divisions: list[dict], districts: list[dict]) -> str:
    now = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# CommuteBD Coverage Statistics",
        "",
        f"Generated: {now}",
        "",
        "Source: `fare.coverage_stats` (PostGIS materialized view)",
        "",
        "## National totals",
        "",
        "| Metric | Count |",
        "|--------|-------|",
    ]
    totals = {
        "bus_stops": sum(d["bus_stops"] for d in divisions),
        "metro_stops": sum(d["metro_stops"] for d in divisions),
        "rail_stops": sum(d["rail_stops"] for d in divisions),
        "water_terminals": sum(d["water_terminals"] for d in divisions),
        "bus_routes": sum(d["bus_routes"] for d in divisions),
        "metro_routes": sum(d["metro_routes"] for d in divisions),
        "rail_routes": sum(d["rail_routes"] for d in divisions),
        "water_routes": sum(d["water_routes"] for d in divisions),
        "education_pois": sum(d["education_pois"] for d in divisions),
    }
    for k, v in totals.items():
        lines.append(f"| {k.replace('_', ' ')} | {v} |")

    lines += [
        "",
        "## By division",
        "",
        "| Division | bus stops | metro | rail | water | bus routes | metro routes | rail routes | water routes | education |",
        "|----------|-----------|-------|------|-------|------------|--------------|-------------|--------------|-----------|",
    ]
    for row in divisions:
        lines.append(
            f"| {row['division']} | {row['bus_stops']} | {row['metro_stops']} | "
            f"{row['rail_stops']} | {row['water_terminals']} | {row['bus_routes']} | "
            f"{row['metro_routes']} | {row['rail_routes']} | {row['water_routes']} | "
            f"{row['education_pois']} |"
        )

    lines += [
        "",
        "## By district (top 50)",
        "",
        "| Division | District | bus | metro | rail | water | bus routes | avg confidence |",
        "|----------|----------|-----|-------|------|-------|------------|----------------|",
    ]
    for row in districts[:50]:
        lines.append(
            f"| {row['division']} | {row['district']} | {row['bus_stops']} | "
            f"{row['metro_stops']} | {row['rail_stops']} | {row['water_terminals']} | "
            f"{row['bus_routes']} | {row['avg_confidence']:.3f} |"
        )

    lines += [
        "",
        f"_Districts omitted from table: {max(0, len(districts) - 50)}._",
        "",
        "Refresh command:",
        "",
        "```",
        "python scripts/run_coverage.py",
        "```",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    from scripts.pipeline_config import get_pg_dsn
    dsn = get_pg_dsn()
    ensure_dirs()
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("psycopg required") from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            refresh_view(cur)
            divisions, districts = fetch_rows(cur)
        conn.commit()

    out = PATHS.validation / "coverage_stats.md"
    out.write_text(render_markdown(divisions, districts), encoding="utf-8")
    print(f"Refreshed fare.coverage_stats and wrote {out}")


if __name__ == "__main__":
    main()
