#!/usr/bin/env bash
# Run the full CommuteBD data pipeline, end-to-end.
#
# Usage:
#   bash run_pipeline.sh           # full rebuild (drops + reloads canonical tables)
#   bash run_pipeline.sh --fast    # skip CSV outputs and validation (DB only)
#
# Requires:
#   - PostgreSQL 15+ with PostGIS, pg_trgm, pgcrypto, btree_gin extensions
#   - psycopg 3 in the active Python environment
#   - env vars: COMMUTEBD_PG_DSN or PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE

set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

SQL_DIR="$ROOT/sql"
SCRIPTS_DIR="$ROOT/scripts"

DB_ONLY=0
for arg in "$@"; do
    case "$arg" in
        --fast) DB_ONLY=1 ;;
        --help)
            echo "Usage: bash run_pipeline.sh [--fast]"
            exit 0
            ;;
    esac
done

echo "== Step 1: applying PostGIS DDL =="
for f in 01_extensions_and_schemas.sql 02_geo_and_poi.sql 03_transit.sql 04_routing.sql 05_fare_and_crowd.sql; do
    echo "  -> $f"
    psql "$PG_DSN_ARGS" -v ON_ERROR_STOP=1 -f "$SQL_DIR/$f"
done

echo "== Step 2: load sources + fare rules =="
python "$SCRIPTS_DIR/etl_load_sources.py" --db

echo "== Step 3: load places + aliases =="
python "$SCRIPTS_DIR/etl_load_places.py" --db

echo "== Step 4: load transport points (stops + terminals + metro) =="
python "$SCRIPTS_DIR/etl_load_transport_points.py" --db

echo "== Step 5: load bus routes (BRTA + community) =="
python "$SCRIPTS_DIR/etl_load_routes.py" --db

echo "== Step 6: load metro / railway / water routes =="
python "$SCRIPTS_DIR/etl_load_metro_rail_water.py" --db

echo "== Step 7: build multimodal graph =="
python "$SCRIPTS_DIR/etl_build_graph.py" --db

echo "== Step 8: generate walk + rickshaw transfers =="
python "$SCRIPTS_DIR/etl_generate_transfers.py"

if [ "$DB_ONLY" -eq 0 ]; then
    echo "== Step 9: run validation checks =="
    python "$SCRIPTS_DIR/run_validation.py"

    echo "== Step 10: refresh coverage stats =="
    python "$SCRIPTS_DIR/run_coverage.py"
fi

echo "== Done =="
