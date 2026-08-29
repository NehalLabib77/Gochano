"""Shared configuration for the CommuteBD data pipeline.

Reads the workspace root, the raw data location, processed output
directory, and the PostgreSQL connection string.  All scripts import
this so the same paths are used end-to-end.

Usage:
    from scripts.pipeline_config import PATHS, get_pg_dsn, ensure_dirs
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def _workspace_root() -> Path:
    env = os.environ.get("COMMUTEBD_WORKSPACE")
    if env:
        return Path(env).expanduser().resolve()
    # scripts/ lives one level below the pipeline root.
    return Path(__file__).resolve().parent.parent


ROOT: Path = _workspace_root()
RAW_DIR: Path = ROOT / "raw"
STAGING_DIR: Path = ROOT / "staging"
PROCESSED_DIR: Path = ROOT / "processed"
SCRIPTS_DIR: Path = ROOT / "scripts"
SQL_DIR: Path = ROOT / "sql"
VALIDATION_DIR: Path = ROOT / "validation"
EXPORTS_DIR: Path = ROOT / "exports"

# The raw CSV/JSON snapshot is shipped under v1.
RAW_CSV_DIR: Path = RAW_DIR / "v1_core_csv"
RAW_JSON_DIR: Path = Path(os.environ.get(
    "COMMUTEBD_RAW_JSON",
    str(ROOT.parent / "backend" / "data" / "commutebd" / "core_dataset" / "json"),
))


@dataclass(frozen=True)
class PipelinePaths:
    root: Path
    raw_csv: Path
    raw_json: Path
    staging: Path
    processed: Path
    scripts: Path
    sql: Path
    validation: Path
    exports: Path


PATHS = PipelinePaths(
    root=ROOT,
    raw_csv=RAW_CSV_DIR,
    raw_json=RAW_JSON_DIR,
    staging=STAGING_DIR,
    processed=PROCESSED_DIR,
    scripts=SCRIPTS_DIR,
    sql=SQL_DIR,
    validation=VALIDATION_DIR,
    exports=EXPORTS_DIR,
)


def ensure_dirs() -> None:
    """Create every working directory if missing."""
    for path in (
        PATHS.raw_csv,
        PATHS.staging,
        PATHS.processed,
        PATHS.validation,
        PATHS.exports,
    ):
        path.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Database connection
# ---------------------------------------------------------------------------

def get_pg_dsn(database: Optional[str] = None) -> str:
    """Build a libpq DSN.

    Honours ``COMMUTEBD_PG_DSN`` (full DSN) or the discrete ``PG*``
    environment variables used by Render / Neon / Docker.  ``database``
    overrides only the dbname component when a discrete URL is in use.
    """
    full = os.environ.get("COMMUTEBD_PG_DSN")
    if full:
        return full
    host = os.environ.get("PGHOST", "localhost")
    port = os.environ.get("PGPORT", "5432")
    user = os.environ.get("PGUSER", "postgres")
    pw = os.environ.get("PGPASSWORD", "postgres")
    dbname = database or os.environ.get("PGDATABASE", "commutebd")
    return f"host={host} port={port} dbname={dbname} user={user} password={pw}"


# ---------------------------------------------------------------------------
# Bangladesh bounding box — used by the validation harness.
# ---------------------------------------------------------------------------

BD_LAT_MIN, BD_LAT_MAX = 20.55, 26.65
BD_LON_MIN, BD_LON_MAX = 88.00, 92.70

# Default transfer parameters (also referenced by the transfers ETL).
DEFAULT_WALK_TRANSFER_M = 800
DEFAULT_RICKSHAW_TRANSFER_M = 2000
DEFAULT_TRANSFER_SPEED_KMH = 4.5  # walking


# Default rickshaw rule used to materialise fallback fare edges.
RICKSHAW_PER_KM_TK = 17.0
RICKSHAW_MIN_TK = 20.0
