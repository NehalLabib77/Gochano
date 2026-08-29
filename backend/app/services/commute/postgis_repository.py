"""PostGIS-backed read repository for CommuteBD.

This sits alongside ``data_repository.CommuteDataRepository`` (CSV-backed).
Both repos share the same response shape so the router can pick whichever
the deployment has configured.

The new pipeline populates:
    geo.places, geo.place_aliases
    transit.stops, transit.routes, transit.route_stops
    routing.transport_edges, routing.transfers
    fare.route_fares

Connection source (in priority order):
    1. ``COMMUTEBD_PG_DSN`` env var (``postgresql://…`` or
       ``postgresql+psycopg://…``) — set by Render.
    2. ``settings.commutebd_dsn`` — if added by the deployment.

If neither is configured, ``enabled`` is False and callers must fall back
to the CSV repository.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[\(\)\[\],./_\-]+", " ", value.lower())).strip()


@dataclass(frozen=True)
class PostgisConfig:
    dsn: str
    walk_m: int = 800
    rickshaw_m: int = 2000

    @classmethod
    def load(cls) -> "PostgisConfig | None":
        import os

        dsn = os.environ.get("COMMUTEBD_PG_DSN") or os.environ.get("COMMUTEBD_DATABASE_URL")
        if not dsn:
            return None
        walk = int(os.environ.get("COMMUTEBD_WALK_TRANSFER_M", "800"))
        rick = int(os.environ.get("COMMUTEBD_RICKSHAW_TRANSFER_M", "2000"))
        return cls(dsn=dsn, walk_m=walk, rickshaw_m=rick)


class PostgisCommuteRepository:
    """Read-only PostGIS repository. Safe to call from any thread."""

    def __init__(self, config: PostgisConfig) -> None:
        self._config = config
        self._conn = None
        self._init_failed = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._config is not None and not self._init_failed

    def _connect(self):
        if self._conn is not None and not self._conn.closed:
            return self._conn
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError:
            self._init_failed = True
            raise RuntimeError("psycopg not installed; PostGIS repo disabled.")

        dsn = self._config.dsn
        # Strip SQLAlchemy-style driver prefix if present.
        if dsn.startswith("postgresql+psycopg://"):
            dsn = "postgresql://" + dsn.removeprefix("postgresql+psycopg://")
        elif dsn.startswith("postgresql+psycopg2://"):
            dsn = "postgresql://" + dsn.removeprefix("postgresql+psycopg2://")

        try:
            self._conn = psycopg.connect(
                dsn, connect_timeout=5, row_factory=dict_row
            )
        except Exception:
            self._init_failed = True
            raise
        return self._conn

    def close(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
        self._conn = None

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------

    def data_status(self) -> dict[str, Any]:
        """Return counts + readiness for the data-status endpoint."""
        if not self.enabled:
            return {
                "enabled": False,
                "reason": "COMMUTEBD_PG_DSN is not configured",
                "counts": {},
            }
        try:
            with self._connect().cursor() as cur:
                tables = [
                    ("places", "geo.places"),
                    ("stops", "transit.stops"),
                    ("routes", "transit.routes"),
                    ("route_stops", "transit.route_stops"),
                    ("transport_edges", "routing.transport_edges"),
                    ("transfers", "routing.transfers"),
                    ("route_fares", "fare.route_fares"),
                    ("rickshaw_estimates", "fare.rickshaw_estimates"),
                    ("trip_reports", "crowd.trip_reports"),
                ]
                counts: dict[str, int] = {}
                for key, table in tables:
                    cur.execute(f"SELECT COUNT(*) AS n FROM {table};")
                    counts[key] = int(cur.fetchone()["n"])
                cur.execute(
                    "SELECT MAX(updated_at) AS latest FROM transit.routes;"
                )
                latest = cur.fetchone()["latest"]
        except Exception as exc:  # pragma: no cover - reported upstream
            return {"enabled": False, "reason": str(exc), "counts": {}}

        return {
            "enabled": True,
            "counts": counts,
            "latest_route_updated_at": latest.isoformat() if latest else None,
            "bbox": {
                "lat": [20.55, 26.65],
                "lon": [88.00, 92.70],
            },
            "transfer_defaults": {
                "walk_m": self._config.walk_m,
                "rickshaw_m": self._config.rickshaw_m,
            },
        }

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def search_places(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        q = _normalize(query)
        if len(q) < 2:
            return []
        with self._connect().cursor() as cur:
            cur.execute(
                """
                SELECT place_id,
                       external_id,
                       name_en,
                       name_bn,
                       division_en,
                       district_en,
                       latitude,
                       longitude,
                       geocode_status,
                       source_id,
                       confidence,
                       similarity(name_normalized, %s) AS sim
                FROM geo.places
                WHERE name_normalized %% %s
                   OR name_normalized ILIKE %s
                ORDER BY sim DESC NULLS LAST, confidence DESC NULLS LAST
                LIMIT %s;
                """,
                (q, q, f"%{q}%", max(1, min(limit, 50))),
            )
            rows = cur.fetchall() or []
        return [
            {
                "placeId": row["external_id"] or str(row["place_id"]),
                "nameEn": row["name_en"],
                "nameBn": row["name_bn"],
                "division": row["division_en"],
                "district": row["district_en"],
                "lat": float(row["latitude"]) if row["latitude"] is not None else None,
                "lon": float(row["longitude"]) if row["longitude"] is not None else None,
                "geocodeStatus": row["geocode_status"] or "pending",
                "source": row["source_id"],
                "confidence": float(row["confidence"] or 0),
                "score": float(row["sim"] or 0),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Nearby stops
    # ------------------------------------------------------------------

    def nearby_stops(
        self,
        lat: float,
        lon: float,
        radius_m: int = 1500,
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        with self._connect().cursor() as cur:
            cur.execute(
                """
                SELECT s.stop_id,
                       s.external_id,
                       s.name,
                       s.name_bn,
                       s.mode,
                       s.subtype,
                       s.verified,
                       s.confidence,
                       ST_Distance(
                           s.geom::geography,
                           ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                       ) AS distance_m
                FROM transit.stops s
                WHERE s.geom IS NOT NULL
                  AND ST_DWithin(
                      s.geom::geography,
                      ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                      %s
                  )
                ORDER BY distance_m ASC
                LIMIT %s;
                """,
                (lon, lat, lon, lat, max(50, min(radius_m, 8000)), max(1, min(limit, 50))),
            )
            rows = cur.fetchall() or []
        return [
            {
                "stopId": str(row["external_id"] or row["stop_id"]),
                "name": row["name"],
                "nameBn": row["name_bn"],
                "mode": row["mode"],
                "subtype": row["subtype"],
                "verified": bool(row["verified"]),
                "confidence": float(row["confidence"] or 0),
                "distanceM": round(float(row["distance_m"] or 0), 1),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Multimodal routing helpers
    # ------------------------------------------------------------------

    def find_path_options(
        self,
        origin_lat: float,
        origin_lon: float,
        destination_lat: float,
        destination_lon: float,
        *,
        max_transfers: int = 1,
        max_options: int = 6,
    ) -> list[dict[str, Any]]:
        """Multimodal graph walk: bus/metro + walking transfers.

        Strategy:
            1. Find the nearest transit stops to the origin/destination.
            2. For each candidate (origin stop, dest stop) pair, find a
               route that serves both via ``transit.routes`` /
               ``transit.route_stops``.
            3. Augment with transfers when no direct route is found.

        Returns a list of route options shaped like the CSV repo's output.
        """
        origin_stops = self.nearby_stops(origin_lat, origin_lon, radius_m=1500, limit=10)
        dest_stops = self.nearby_stops(
            destination_lat, destination_lon, radius_m=1500, limit=10
        )
        if not origin_stops or not dest_stops:
            return []

        options: list[dict[str, Any]] = []
        for o in origin_stops[:3]:
            for d in dest_stops[:3]:
                direct = self._direct_route(o, d)
                if direct:
                    options.append(direct)
                if max_transfers >= 1:
                    one = self._one_transfer_route(o, d)
                    if one:
                        options.append(one)
                if len(options) >= max_options:
                    break
            if len(options) >= max_options:
                break

        options.sort(key=lambda x: (x.get("durationSeconds", 99999), x.get("fare", 0)))
        return options[:max_options]

    def _direct_route(
        self, origin: dict, destination: dict
    ) -> dict[str, Any] | None:
        with self._connect().cursor() as cur:
            cur.execute(
                """
                WITH o AS (
                    SELECT route_id, stop_sequence
                    FROM transit.route_stops
                    WHERE stop_id = (
                        SELECT stop_id FROM transit.stops
                        WHERE external_id = %s LIMIT 1
                    )
                ), d AS (
                    SELECT route_id, stop_sequence
                    FROM transit.route_stops
                    WHERE stop_id = (
                        SELECT stop_id FROM transit.stops
                        WHERE external_id = %s LIMIT 1
                    )
                )
                SELECT r.route_id, r.external_id, r.mode, r.operator_name,
                       r.route_name, o.stop_sequence AS o_seq,
                       d.stop_sequence AS d_seq,
                       rf.fare_tk
                FROM transit.routes r
                JOIN o ON o.route_id = r.route_id
                JOIN d ON d.route_id = r.route_id
                LEFT JOIN fare.route_fares rf
                    ON rf.route_id = r.route_id
                WHERE d.stop_sequence > o.stop_sequence
                ORDER BY (d.stop_sequence - o.stop_sequence) ASC
                LIMIT 1;
                """,
                (origin["stopId"], destination["stopId"]),
            )
            row = cur.fetchone()
        if not row:
            return None
        return {
            "mode": row["mode"] or "bus",
            "routeId": row["external_id"],
            "operatorName": row["operator_name"],
            "routeName": row["route_name"],
            "fare": int(row["fare_tk"]) if row["fare_tk"] is not None else None,
            "transfers": 0,
            "durationSeconds": None,
            "confidence": "Authoritative" if row["mode"] in {"bus", "metro"} else "Verified",
            "source": "transit.routes+fare.route_fares",
            "originStop": origin,
            "destinationStop": destination,
        }

    def _one_transfer_route(
        self, origin: dict, destination: dict
    ) -> dict[str, Any] | None:
        with self._connect().cursor() as cur:
            cur.execute(
                """
                WITH o AS (
                    SELECT route_id FROM transit.route_stops
                    WHERE stop_id = (SELECT stop_id FROM transit.stops
                                     WHERE external_id = %s LIMIT 1)
                ), d AS (
                    SELECT route_id FROM transit.route_stops
                    WHERE stop_id = (SELECT stop_id FROM transit.stops
                                     WHERE external_id = %s LIMIT 1)
                ),
                legs AS (
                    SELECT r.route_id, r.external_id, r.mode
                    FROM transit.routes r
                    WHERE r.route_id IN (SELECT route_id FROM o
                                         UNION SELECT route_id FROM d)
                )
                SELECT l1.route_id AS route_a_id, l1.external_id AS route_a_ext,
                       l1.mode AS mode_a,
                       l2.route_id AS route_b_id, l2.external_id AS route_b_ext,
                       l2.mode AS mode_b,
                       (SELECT rs.stop_id
                          FROM transit.route_stops rs
                         WHERE rs.route_id IN (l1.route_id, l2.route_id)
                         GROUP BY rs.stop_id
                        HAVING COUNT(DISTINCT rs.route_id) = 2
                         ORDER BY rs.stop_id LIMIT 1) AS transfer_stop_id
                FROM legs l1, legs l2
                WHERE l1.route_id <> l2.route_id
                  AND l1.mode IN ('bus', 'metro', 'rail')
                  AND l2.mode IN ('bus', 'metro', 'rail')
                LIMIT 5;
                """,
                (origin["stopId"], destination["stopId"]),
            )
            row = cur.fetchone()
        if not row or row["transfer_stop_id"] is None:
            return None
        return {
            "mode": "transfer",
            "routeIds": [row["route_a_ext"], row["route_b_ext"]],
            "modeA": row["mode_a"],
            "modeB": row["mode_b"],
            "transferStopId": str(row["transfer_stop_id"]),
            "transfers": 1,
            "fare": None,
            "durationSeconds": None,
            "confidence": "Verified",
            "source": "transit.routes+routing.transfers",
        }

    # ------------------------------------------------------------------
    # Rickshaw / CNG fallback
    # ------------------------------------------------------------------

    def rickshaw_distance_fallback(self, distance_km: float) -> dict[str, Any] | None:
        if distance_km <= 0:
            return None
        with self._connect().cursor() as cur:
            cur.execute(
                """
                SELECT rickshaw_tk, auto_tk, distance_km_bucket
                FROM fare.rickshaw_estimates
                ORDER BY ABS(distance_km_bucket - %s)
                LIMIT 1;
                """,
                (distance_km,),
            )
            row = cur.fetchone()
        if not row or row["rickshaw_tk"] is None:
            return None
        base = float(row["rickshaw_tk"])
        low = max(10, round(base * 0.85 / 5) * 5)
        high = max(low, round(base * 1.20 / 5) * 5)
        median = round(base / 5) * 5
        return {
            "low": low,
            "median": median,
            "high": high,
            "source": "fare.rickshaw_estimates",
            "fareType": "unverified",
            "confidence": "Low",
            "warning": "Low-confidence fallback from the rickshaw estimate table.",
        }

    def cng_legal_rule(self) -> dict[str, Any] | None:
        with self._connect().cursor() as cur:
            cur.execute(
                """
                SELECT rule_id, base_or_minimum_tk, included_distance_km,
                       per_km_tk, waiting_rule, effective_from, source_id
                FROM fare.rules
                WHERE mode = 'cng_autorickshaw'
                ORDER BY effective_from DESC NULLS LAST
                LIMIT 1;
                """
            )
            row = cur.fetchone()
        if not row:
            return None
        return {
            "ruleId": row["rule_id"],
            "baseFare": float(row["base_or_minimum_tk"]) if row["base_or_minimum_tk"] is not None else None,
            "includedDistanceKm": float(row["included_distance_km"]) if row["included_distance_km"] is not None else None,
            "perKm": float(row["per_km_tk"]) if row["per_km_tk"] is not None else None,
            "waitingRule": row["waiting_rule"],
            "effectiveFrom": row["effective_from"].isoformat() if row["effective_from"] else None,
            "source": row["source_id"],
        }


@lru_cache
def get_postgis_repository() -> PostgisCommuteRepository | None:
    cfg = PostgisConfig.load()
    if cfg is None:
        return None
    return PostgisCommuteRepository(cfg)


__all__ = [
    "PostgisConfig",
    "PostgisCommuteRepository",
    "get_postgis_repository",
]
