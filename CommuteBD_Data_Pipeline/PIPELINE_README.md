# CommuteBD Data Pipeline

Transforms the raw `CommuteBD_Bangladesh_Master_v1` dataset into a queryable
PostGIS-backed national transport database and multimodal routing graph.

The pipeline is the data-foundation layer between the immutable raw ZIP
and the FastAPI backend. It does **not** ship raw CSVs to Render; only the
PostgreSQL dump is needed for the API tier.

## Layout

```text
CommuteBD_Data_Pipeline/
├── raw/
│   ├── v1_core_csv/    # byte-for-byte copy of core_dataset/csv (read-only)
│   └── v1_core_json/   # byte-for-byte copy of core_dataset/json (read-only)
├── staging/            # reserved for staging.* mirror tables if needed
├── processed/          # CSV outputs for offline review (gitignored in prod)
├── scripts/            # ETL scripts + validation + coverage
├── sql/                # 5 DDL files, applied in numerical order
├── validation/         # DATA_VALIDATION_REPORT.md + coverage_stats.md
├── exports/            # optional export bundles (PG dump, JSON snapshots)
├── run_pipeline.sh     # one-shot orchestrator
└── PIPELINE_README.md   # this file
```

## Quick start

```bash
# 1. Install Postgres extensions (one-time per database)
psql -c "CREATE DATABASE commutebd;"
psql -d commutebd -c "CREATE EXTENSION postgis; CREATE EXTENSION pg_trgm; CREATE EXTENSION pgcrypto; CREATE EXTENSION btree_gin;"

# 2. Set DSN (any of these works)
export COMMUTEBD_PG_DSN="postgresql://user:pass@host:5432/commutebd"
# or individual PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE

# 3. Run the full pipeline
cd CommuteBD_Data_Pipeline
bash run_pipeline.sh
```

## Step-by-step ordering

| # | Script                       | Output                                                                 |
|---|------------------------------|------------------------------------------------------------------------|
| 1 | `sql/01_extensions_and_schemas.sql` | extensions, schemas, source registry, confidence levels, country bounds |
| 2 | `sql/02_geo_and_poi.sql`     | `geo.places`, `poi.education`, `geo.place_aliases`                    |
| 3 | `sql/03_transit.sql`         | `transit.stops`, `transit.routes`, `transit.route_stops`, mode tables |
| 4 | `sql/04_routing.sql`         | `routing.nodes`, `routing.transport_edges`, `routing.transfers`        |
| 5 | `sql/05_fare_and_crowd.sql`  | `fare.rules`, `fare.route_fares`, `crowd.trip_reports`, coverage view  |
| 6 | `etl_load_sources.py`        | `fare.source_registry` + `fare.rules` + `fare.history`                |
| 7 | `etl_load_places.py`         | `geo.places` + `geo.place_aliases`                                    |
| 8 | `etl_load_transport_points.py` | `transit.stops` from place-name heuristics + metro stations        |
| 9 | `etl_load_routes.py`         | `transit.routes` + `transit.route_stops` + `fare.route_fares`         |
| 10 | `etl_load_metro_rail_water.py` | `transit.routes` (rail/water) + `transit.metro_edges`               |
| 11 | `etl_build_graph.py`         | `routing.transport_edges` from `transit.route_stops`                  |
| 12 | `etl_generate_transfers.py`  | `routing.transfers` (walk ≤ 800 m, rickshaw ≤ 2000 m)                 |
| 13 | `run_validation.py`          | `validation/DATA_VALIDATION_REPORT.md`                                |
| 14 | `run_coverage.py`            | `validation/coverage_stats.md` + refresh `fare.coverage_stats`        |

Each ETL script accepts `--csv` to emit files to `processed/` and `--db` to
load directly into PostgreSQL. The orchestrator uses `--db` so the CSV
outputs are only generated when you ask for them.

## Schema organisation

| Schema    | Purpose                                                        |
|-----------|----------------------------------------------------------------|
| `geo`     | Bangladesh-specific geography: places, admin units, aliases     |
| `poi`     | Interest points: key places, education (EIIN-coded)            |
| `transit` | Stops + routes per mode (bus, metro, rail, launch, ferry)      |
| `routing` | Multimodal graph (transport edges, transfers, node registry)   |
| `fare`    | Fare rules, history, route fares, rickshaw estimates           |
| `crowd`   | User-submitted trip reports awaiting moderation                |
| `staging` | Mirror tables for two-phase loads (raw → staging → canonical)   |

## Confidence scoring

Every row carries a `confidence` value in `[0.0, 1.0]` based on
`fare.confidence_levels`:

| Band      | Range      | Use case                                  |
|-----------|------------|-------------------------------------------|
| Official  | 0.95–1.00  | BRTA, metro authority, BD Railway         |
| Verified  | 0.80–0.94  | Operator-supplied, cross-referenced       |
| Inferred  | 0.60–0.79  | Stop name heuristics, route matching      |
| Estimated | 0.40–0.59  | Distance-based fallbacks, community data |
| Unknown   | 0.00–0.39  | Reserved / rejected rows                  |

## Environment variables

| Variable          | Purpose                                  |
|-------------------|------------------------------------------|
| `COMMUTEBD_PG_DSN`| Full `postgresql://…` DSN (preferred)    |
| `PGHOST`          | Postgres host                            |
| `PGPORT`          | Postgres port                            |
| `PGUSER`          | Postgres user                            |
| `PGPASSWORD`      | Postgres password                        |
| `PGDATABASE`      | Database name                            |
| `COMMUTEBD_WORKSPACE` | Override the pipeline root path      |
| `COMMUTEBD_RAW_JSON`  | Path to `commutebd_bootstrap_v1.json` |

## Versioning policy

- `raw/v1_core_csv/` is **immutable**. Future bundles live at `raw/v2_*/`.
- A new version produces a fresh schema run; the canonical tables are
  truncated and reloaded (the data is small enough — under a few hundred
  MB at most — that full reload is simpler than diff-merge).
- Bump the version by copying the new bundle into `raw/vN_*/` and
  editing `pipeline_config.py` (`RAW_CSV_DIR`) to point at it.

## Common recipes

```bash
# Run only the validation report (no rebuild)
python scripts/run_validation.py

# Build only the graph after editing route_stops
python scripts/etl_build_graph.py --db
python scripts/etl_generate_transfers.py

# Re-render coverage stats
python scripts/run_coverage.py

# Fast DB-only rebuild without validation/coverage
bash run_pipeline.sh --fast
```

## Why not use the 929k raw endpoint nodes as a graph?

The endpoint nodes in `raw/v1_core_csv/endpoints*.csv` represent every
named place in the country; using them directly would produce an
explosively dense graph that doesn't match actual transport behaviour.
Instead, route topology comes from the official ordered stop lists in
`transit.route_stops` and road routing is delegated to OSRM for
microscopic car/bike paths that the app needs.

## Deployment

The Render-tier deployment only requires:

1. A PostgreSQL dump of the seven schemas (`pg_dump --schema-only`
   alongside `pg_dump --data-only`).
2. The FastAPI backend in `backend/`.

The 100 MB+ raw CSVs and the bootstrap JSON stay in versioned storage,
not in the production image.