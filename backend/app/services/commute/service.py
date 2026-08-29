from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.schemas import CommutePlaceInput, CommuteRoutesRequest
from app.services.commute.fare_engine import FareEngine
from app.services.commute.routing import Coordinate, MapRoutingProvider, get_routing_provider
from app.database.repositories.postgres_repository import CommutePostgresRepository
from app.services.commute.postgis_repository import (
    PostgisCommuteRepository,
    get_postgis_repository,
)


class CommuteService:
    """Application service for the PostgreSQL-backed CommuteBD endpoints.

    Two read paths can coexist:

    * ``self.repo`` — legacy SQLAlchemy-backed ``CommutePostgresRepository``
      that talks to the Phase 2 ``places``/``brta_routes``/``bus_services``
      tables (kept for existing tests and the in-memory SQLite fallback).
    * ``self.pipeline`` — the new ``PostgisCommuteRepository`` that reads
      the schemas built by the ``CommuteBD_Data_Pipeline`` package
      (``geo.places``, ``transit.routes``, ``fare.route_fares``…). When
      ``COMMUTEBD_PG_DSN`` is configured on Render, this layer is enabled
      and ``data_status()`` surfaces its readiness alongside the legacy
      counts so the Flutter dashboard can tell which backend served the
      query.
    """

    def __init__(
        self,
        repo: CommutePostgresRepository | None = None,
        routing_provider: MapRoutingProvider | None = None,
        pipeline_repo: PostgisCommuteRepository | None = None,
    ) -> None:
        self.repo = repo or CommutePostgresRepository()
        self.routing = routing_provider or get_routing_provider()
        self.fare_engine = FareEngine(repo=self.repo)
        self.pipeline = pipeline_repo
        # Late-init the pipeline repo so the service can be instantiated
        # even when ``COMMUTEBD_PG_DSN`` is unset (the common case during
        # local tests and during boot before the orchestrator has finished).
        if self.pipeline is None:
            try:
                self.pipeline = get_postgis_repository()
            except Exception:
                self.pipeline = None

    def data_status(self) -> dict[str, Any]:
        status = self.repo.data_status()
        pipeline_status: dict[str, Any] | None = None
        if self.pipeline is not None:
            try:
                pipeline_status = self.pipeline.data_status()
            except Exception as exc:  # pragma: no cover - reported upstream
                pipeline_status = {"enabled": False, "reason": str(exc)}
        status["pipeline"] = pipeline_status or {
            "enabled": False,
            "reason": "COMMUTEBD_PG_DSN is not configured",
        }
        return status

    def search_places_pipeline(self, query: str, limit: int = 15) -> dict[str, Any]:
        if self.pipeline is None:
            return {
                "source": "pipeline-unavailable",
                "query": query,
                "results": [],
                "warning": "PostGIS pipeline is not configured on this deployment.",
            }
        return {
            "source": "pipeline",
            "query": query,
            "results": self.pipeline.search_places(query, limit=limit),
        }

    def nearby_stops_pipeline(
        self, lat: float, lon: float, radius_m: int = 1500, limit: int = 25
    ) -> dict[str, Any]:
        if self.pipeline is None:
            return {
                "source": "pipeline-unavailable",
                "center": {"lat": lat, "lon": lon},
                "radiusM": radius_m,
                "results": [],
                "warning": "PostGIS pipeline is not configured on this deployment.",
            }
        return {
            "source": "pipeline",
            "center": {"lat": lat, "lon": lon},
            "radiusM": radius_m,
            "results": self.pipeline.nearby_stops(lat, lon, radius_m, limit=limit),
        }

    def pipeline_status(self) -> dict[str, Any]:
        if self.pipeline is None:
            return {
                "enabled": False,
                "reason": "COMMUTEBD_PG_DSN is not configured",
            }
        return self.pipeline.data_status()

    def search_places(self, query: str, limit: int = 15) -> dict[str, Any]:
        return {
            "source": "postgres",
            "query": query,
            "results": self.repo.search_places(query, limit=limit),
        }

    def nearby_stops(self, lat: float, lon: float, radius_m: int = 1500) -> dict[str, Any]:
        return {
            "source": "postgres",
            "center": {"lat": lat, "lon": lon},
            "radiusM": radius_m,
            "results": self.repo.nearby_stops(lat, lon, radius_m),
        }

    async def _resolve_input(self, item: CommutePlaceInput) -> dict[str, Any]:
        place: dict[str, Any] | None = None
        if item.place_id:
            place = self.repo.get_place(item.place_id)
        elif item.name:
            results = self.repo.search_places(item.name, limit=5)
            if results:
                first = results[0]
                place = self.repo.get_place(str(first["placeId"]))

        name = item.name or (str(place.get("name_en")) if place else "")
        place_id = item.place_id or (str(place.get("place_id")) if place else None)
        lat = item.lat
        lon = item.lon
        if lat is None and place:
            try:
                lat = float(place["latitude"]) if place.get("latitude") is not None else None
            except Exception:
                lat = None
        if lon is None and place:
            try:
                lon = float(place["longitude"]) if place.get("longitude") is not None else None
            except Exception:
                lon = None

        # Many imported place rows are intentionally pending geocoding. If
        # coordinates are missing, resolve only the coordinates through the
        # configured real geocoder; retain the canonical dataset place id.
        if (lat is None or lon is None) and name:
            external = await self.routing.search(name, limit=1)
            if external:
                lat = float(external[0]["lat"])
                lon = float(external[0]["lon"])

        if lat is None or lon is None:
            raise ValueError(f"Coordinates are unavailable for {name or place_id or 'selected place'}")
        return {
            "placeId": place_id,
            "name": name or place_id or "Selected place",
            "lat": float(lat),
            "lon": float(lon),
            "source": "postgres" if place else "input/geocoder",
        }

    @staticmethod
    def _recommendations(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for option in options:
            badges = [str(v) for v in option.get("badges") or []]
            if "Recommended" in badges:
                category = "recommended"
            elif "Cheapest" in badges:
                category = "cheapest"
            elif "Fastest" in badges:
                category = "fastest"
            else:
                category = "alternative"
            results.append({**option, "category": category})
        return results

    async def routes(self, body: CommuteRoutesRequest) -> dict[str, Any]:
        origin = await self._resolve_input(body.origin)
        destination = await self._resolve_input(body.destination)

        route = await self.routing.route(
            Coordinate(lat=origin["lat"], lon=origin["lon"]),
            Coordinate(lat=destination["lat"], lon=destination["lon"]),
        )

        # Use canonical human-readable names for FareEngine. The PostgreSQL
        # repository resolves those names back to place IDs for BRTA fare
        # lookup, while MetroFareService can match station names directly.
        options = self.fare_engine.options(
            origin_name=str(origin["name"]),
            destination_name=str(destination["name"]),
            distance_km=float(route["distanceKm"]),
            driving_minutes=int(route["durationMinutes"]),
        )

        transit_candidates: list[dict[str, Any]] = []
        if origin.get("placeId") and destination.get("placeId"):
            try:
                transit_candidates = self.repo.bus_route_via_services(
                    str(origin["placeId"]),
                    str(destination["placeId"]),
                    limit=6,
                )
            except Exception:
                transit_candidates = []

        return {
            "origin": origin,
            "destination": destination,
            "distanceKm": route["distanceKm"],
            "estimatedDurationMin": route["durationMinutes"],
            "polyline": route["polyline"],
            "routingProvider": route["provider"],
            "liveTraffic": False,
            "recommendations": self._recommendations(options),
            "transitCandidates": transit_candidates,
            "dataSource": "postgres",
            "disclaimer": (
                "Route time is a map estimate without fabricated live traffic. "
                "Each fare result preserves its official, crowdsourced, historical, or estimated source label."
            ),
        }


@lru_cache
def get_commute_service() -> CommuteService:
    return CommuteService()
