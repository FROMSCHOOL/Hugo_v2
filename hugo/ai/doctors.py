"""Nearby health-provider listings sourced directly from OpenStreetMap data."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
_CACHE_TTL_SECONDS = 600.0
_CACHE: dict[tuple[float, float, str], tuple[float, list[ProviderListing]]] = {}


@dataclass(slots=True)
class ProviderListing:
    name: str
    category: str
    latitude: float
    longitude: float
    source_url: str
    website_url: str = ""
    address: str = ""
    distance_km: float = 0.0


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    value = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return earth_radius * 2 * math.atan2(math.sqrt(value), math.sqrt(max(0.0, 1 - value)))


def _element_coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    lat = element.get("lat")
    lon = element.get("lon")
    if lat is None or lon is None:
        center = element.get("center")
        if isinstance(center, dict):
            lat, lon = center.get("lat"), center.get("lon")
    try:
        latitude, longitude = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    return latitude, longitude


def parse_provider_elements(
    elements: list[dict[str, Any]],
    *,
    latitude: float,
    longitude: float,
    limit: int = 8,
) -> list[ProviderListing]:
    """Convert real OSM elements to bounded, named provider records."""
    providers: list[ProviderListing] = []
    seen: set[tuple[str, str]] = set()
    for element in elements:
        tags = element.get("tags")
        if not isinstance(tags, dict):
            continue
        name = str(tags.get("name", "")).strip()
        kind, osm_id = str(element.get("type", "")), str(element.get("id", ""))
        if not name or not kind or not osm_id or (kind, osm_id) in seen:
            continue
        coords = _element_coordinates(element)
        if coords is None:
            continue
        provider_lat, provider_lon = coords
        distance = _distance_km(latitude, longitude, provider_lat, provider_lon)
        if distance > 10:
            continue

        category = str(
            tags.get("healthcare:speciality")
            or tags.get("healthcare")
            or tags.get("amenity")
            or "health provider"
        ).replace("_", " ").strip()
        address = str(tags.get("addr:full", "")).strip()
        if not address:
            address = ", ".join(
                str(tags[key]).strip()
                for key in ("addr:street", "addr:city", "addr:postcode")
                if tags.get(key)
            )
        website = str(tags.get("contact:website") or tags.get("website") or "").strip()
        if website and not re.match(r"^https?://", website, re.I):
            website = "https://" + website
        source = f"https://www.openstreetmap.org/{kind}/{osm_id}"
        providers.append(
            ProviderListing(
                name=name,
                category=category,
                latitude=provider_lat,
                longitude=provider_lon,
                source_url=source,
                website_url=website,
                address=address,
                distance_km=distance,
            )
        )
        seen.add((kind, osm_id))

    providers.sort(key=lambda item: item.distance_km)
    return providers[:limit]


def _specialty_filter(request: str) -> str:
    text = request.lower()
    if "dentist" in text or "dental" in text:
        return 'nwr(around:{radius},{lat},{lon})["amenity"="dentist"]["name"];'
    if any(word in text for word in ("eye doctor", "optometrist", "ophthalmologist")):
        return 'nwr(around:{radius},{lat},{lon})["healthcare"~"^(optometrist|ophthalmologist)$"]["name"];'
    if any(word in text for word in ("physiotherapist", "physical therapist")):
        return 'nwr(around:{radius},{lat},{lon})["healthcare"="physiotherapist"]["name"];'
    if "pharmacy" in text:
        return 'nwr(around:{radius},{lat},{lon})["amenity"="pharmacy"]["name"];'
    return (
        'nwr(around:{radius},{lat},{lon})["amenity"~"^(doctors|clinic|hospital|dentist)$"]["name"];'
        'nwr(around:{radius},{lat},{lon})["healthcare"~"^(doctor|clinic|hospital|dentist|centre|psychotherapist)$"]["name"];'
    )


async def find_nearby_providers(
    latitude: float,
    longitude: float,
    *,
    request: str = "doctor",
    radius_m: int = 5000,
) -> list[ProviderListing]:
    """Query a small area from OSM; return only explicitly mapped, named places."""
    rounded_lat, rounded_lon = round(latitude, 3), round(longitude, 3)
    specialty = "dentist" if "dent" in request.lower() else "eye" if "eye" in request.lower() else "general"
    cache_key = (rounded_lat, rounded_lon, specialty)
    now = asyncio.get_running_loop().time()
    cached = _CACHE.get(cache_key)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return list(cached[1])

    query_lines = _specialty_filter(request).format(
        radius=max(1000, min(int(radius_m), 10000)), lat=rounded_lat, lon=rounded_lon
    )
    query = f"[out:json][timeout:20];({query_lines});out center tags;"
    try:
        import httpx

        async with httpx.AsyncClient(timeout=25.0) as client:
            response = await client.post(
                _OVERPASS_URL,
                data={"data": query},
                headers={"User-Agent": "HugoCompanion/1.0 (nearby provider lookup)"},
            )
            response.raise_for_status()
            body = response.json()
    except Exception as exc:
        logger.warning("Nearby provider data lookup failed: %s", exc)
        return []

    elements = body.get("elements", []) if isinstance(body, dict) else []
    providers = parse_provider_elements(
        elements if isinstance(elements, list) else [],
        latitude=latitude,
        longitude=longitude,
    )
    _CACHE[cache_key] = (now, list(providers))
    return providers
