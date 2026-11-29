"""The minimal Subway Builder mod that registers the city.

Game 1.8 serves a city's data files and tiles itself from ``cities/data/<CODE>/``; the
only thing it cannot learn from disk is that the city exists. The mod registers it (name,
view, population, country, difficulty and the new-game preview) and adds it to the
country's tab — nothing else.
"""

from __future__ import annotations

import base64
import json

from rmsp.config import settings

MOD_ID = "rmsp"
MINIMUM_GAME_VERSION = "1.8.0"


def preview_data_url(preview: bytes) -> str:
    return "data:image/webp;base64," + base64.b64encode(preview).decode("ascii")


def city(population: int, preview: bytes | None = None) -> dict:
    registered = {
        "code": settings.code,
        "name": settings.name,
        "description": settings.description,
        "population": population,
        "country": settings.country,
        "difficulty": settings.difficulty,
        "minZoom": settings.min_zoom,
        "initialViewState": {
            "latitude": settings.center_lat,
            "longitude": settings.center_lng,
            "zoom": settings.zoom,
            "bearing": 0,
        },
    }
    if preview:
        registered["mapImageUrl"] = preview_data_url(preview)
    return registered


def manifest(version: str) -> dict:
    return {
        "id": MOD_ID,
        "name": f"{settings.name} ({settings.code})",
        "description": settings.description,
        "version": version,
        "author": {"name": "Rodrigo Roque"},
        "main": "index.js",
        "dependencies": {"subway-builder": f">={MINIMUM_GAME_VERSION}"},
    }


def script(population: int, preview: bytes | None = None) -> str:
    city_json = json.dumps(city(population, preview), ensure_ascii=False, indent=2)
    tab_json = json.dumps(
        {
            "id": settings.country,
            "label": settings.country_label,
            "emoji": settings.country_emoji,
            "cityCodes": [settings.code],
        },
        ensure_ascii=False,
    )
    return (
        "(() => {\n"
        "  const api = window.SubwayBuilderAPI;\n"
        f"  api.registerCity({city_json.replace(chr(10), chr(10) + '  ')});\n"
        f"  api.cities.registerTab({tab_json});\n"
        "})();\n"
    )
