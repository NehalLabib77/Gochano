"""Load reference + lookup tables.

Reads ``sources.csv`` and ``fare_rules.csv`` from the raw layer and
writes them into:

    fare.source_registry
    fare.rules
    fare.history (one entry per rule)

Run from the workspace root:

    python -m scripts.etl_load_sources            # writes to PostgreSQL
    python -m scripts.etl_load_sources --csv      # writes to processed/*.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Iterable

# Allow `python scripts/etl_load_sources.py` from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pipeline_config import PATHS, ensure_dirs, get_pg_dsn  # noqa: E402


SOURCES_CSV = PATHS.raw_csv / "sources.csv"
FARE_RULES_CSV = PATHS.raw_csv / "fare_rules.csv"


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def load_sources_csv() -> list[dict[str, str]]:
    if not SOURCES_CSV.exists():
        raise FileNotFoundError(f"Missing raw file: {SOURCES_CSV}")
    with SOURCES_CSV.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return [dict(row) for row in reader]


def load_fare_rules_csv() -> list[dict[str, str]]:
    if not FARE_RULES_CSV.exists():
        raise FileNotFoundError(f"Missing raw file: {FARE_RULES_CSV}")
    with FARE_RULES_CSV.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return [dict(row) for row in reader]


# ---------------------------------------------------------------------------
# CSV-mode writer (no database needed)
# ---------------------------------------------------------------------------

def write_processed_csv(
    sources: list[dict[str, str]],
    fare_rules: list[dict[str, str]],
) -> None:
    ensure_dirs()
    out = PATHS.processed
    (out / "sources.csv").write_text(
        _to_csv(sources, [
            "source_id", "title", "source_type", "url", "source_date",
            "reliability", "recommended_use", "notes",
        ]),
        encoding="utf-8",
    )
    (out / "fare_rules.csv").write_text(
        _to_csv(fare_rules, [
            "rule_id" if "rule_id" in fare_rules[0] else "fare_rule_id",
            "mode", "coverage", "effective_from",
            "base_or_minimum_tk", "included_distance_km", "per_km_tk",
            "waiting_rule", "other_rule", "production_status",
            "source_id",
        ]),
        encoding="utf-8",
    )


def _to_csv(rows: Iterable[dict[str, str]], headers: list[str]) -> str:
    rows = list(rows)
    if not rows:
        return ",".join(headers) + "\n"
    out = [",".join(headers)]
    for row in rows:
        cells = [str(row.get(h, "") or "").replace("\n", " ").replace(",", ";") for h in headers]
        out.append(",".join(cells))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Database writer
# ---------------------------------------------------------------------------

def write_to_db(
    sources: list[dict[str, str]],
    fare_rules: list[dict[str, str]],
    dsn: str,
) -> None:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "psycopg is required for database mode; install with `pip install psycopg[binary]`."
        ) from exc

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS fare;")
            # Source registry.
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS fare.source_registry (
                    source_id       text PRIMARY KEY,
                    title           text NOT NULL,
                    source_type     text,
                    url             text,
                    source_date     text,
                    reliability     text,
                    recommended_use text,
                    notes           text,
                    ingested_at     timestamptz NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS fare.rules (
                    rule_id              text PRIMARY KEY,
                    mode                 text NOT NULL,
                    coverage             text,
                    effective_from       text,
                    base_or_minimum_tk   numeric(10,2),
                    included_distance_km numeric(10,3),
                    per_km_tk            numeric(10,3),
                    waiting_rule         text,
                    other_rule           text,
                    production_status    text,
                    source_id            text REFERENCES fare.source_registry(source_id),
                    updated_at           timestamptz NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS fare.history (
                    history_id  bigserial PRIMARY KEY,
                    rule_id     text NOT NULL,
                    changed_at  timestamptz NOT NULL DEFAULT now(),
                    changed_by  text,
                    snapshot    jsonb NOT NULL,
                    source_id   text
                );
                """
            )

            for src in sources:
                cur.execute(
                    """
                    INSERT INTO fare.source_registry(source_id, title, source_type, url,
                                                     source_date, reliability, recommended_use, notes)
                    VALUES (%(source_id)s, %(title)s, %(source_type)s, %(url)s,
                            %(source_date)s, %(reliability)s, %(recommended_use)s, %(notes)s)
                    ON CONFLICT (source_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        source_type = EXCLUDED.source_type,
                        url = EXCLUDED.url,
                        source_date = EXCLUDED.source_date,
                        reliability = EXCLUDED.reliability,
                        recommended_use = EXCLUDED.recommended_use,
                        notes = EXCLUDED.notes;
                    """,
                    {
                        "source_id": src.get("source_id"),
                        "title": src.get("title"),
                        "source_type": src.get("source_type"),
                        "url": src.get("url"),
                        "source_date": src.get("source_date"),
                        "reliability": src.get("reliability"),
                        "recommended_use": src.get("recommended_use"),
                        "notes": src.get("notes"),
                    },
                )

            for rule in fare_rules:
                rule_id = rule.get("fare_rule_id") or rule.get("rule_id")
                cur.execute(
                    """
                    INSERT INTO fare.rules(rule_id, mode, coverage, effective_from,
                                           base_or_minimum_tk, included_distance_km, per_km_tk,
                                           waiting_rule, other_rule, production_status, source_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (rule_id) DO UPDATE SET
                        mode = EXCLUDED.mode,
                        coverage = EXCLUDED.coverage,
                        effective_from = EXCLUDED.effective_from,
                        base_or_minimum_tk = EXCLUDED.base_or_minimum_tk,
                        included_distance_km = EXCLUDED.included_distance_km,
                        per_km_tk = EXCLUDED.per_km_tk,
                        waiting_rule = EXCLUDED.waiting_rule,
                        other_rule = EXCLUDED.other_rule,
                        production_status = EXCLUDED.production_status,
                        source_id = EXCLUDED.source_id,
                        updated_at = now();
                    """,
                    (
                        rule_id,
                        rule.get("mode"),
                        rule.get("coverage"),
                        rule.get("effective_from"),
                        _to_decimal(rule.get("base_or_minimum_fare_tk")),
                        _to_decimal(rule.get("included_distance_km")),
                        _to_decimal(rule.get("per_km_tk")),
                        rule.get("waiting_rule"),
                        rule.get("other_rule"),
                        rule.get("production_status"),
                        rule.get("source_id"),
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO fare.history(rule_id, snapshot, source_id)
                    VALUES (%s, %s::jsonb, %s);
                    """,
                    (
                        rule_id,
                        json.dumps(rule),
                        rule.get("source_id"),
                    ),
                )
        conn.commit()


def _to_decimal(value: str | None):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        action="store_true",
        help="Write processed CSVs only (no database).",
    )
    parser.add_argument(
        "--db",
        action="store_true",
        help="Write to PostgreSQL using COMMUTEBD_PG_DSN.",
    )
    args = parser.parse_args()

    sources = load_sources_csv()
    fare_rules = load_fare_rules_csv()

    if args.csv:
        write_processed_csv(sources, fare_rules)
        print(f"Wrote {len(sources)} sources and {len(fare_rules)} fare rules to {PATHS.processed}/.")
        return

    if args.db:
        dsn = get_pg_dsn()
        write_to_db(sources, fare_rules, dsn)
        print(f"Loaded {len(sources)} sources and {len(fare_rules)} fare rules into the database.")
        return

    # Default: both CSV and DB when DB is configured.
    write_processed_csv(sources, fare_rules)
    try:
        dsn = get_pg_dsn()
    except Exception:
        print("No database DSN configured; CSV output only.")
        return
    try:
        write_to_db(sources, fare_rules, dsn)
        print(f"Loaded {len(sources)} sources and {len(fare_rules)} fare rules into the database.")
    except Exception as exc:
        print(f"Database write skipped: {exc}")


if __name__ == "__main__":
    main()