"""The minimal Subway Builder mod that registers the city.

Game 1.8 serves a city's data files and tiles itself from ``cities/data/<CODE>/``; the
only thing it cannot learn from disk is that the city exists. The mod registers it (name,
view, population, country, difficulty and the new-game preview) and adds it to the
country's tab. The game only ships flags for a few countries and draws the others as their
two-letter code, so the mod also swaps that placeholder for the country's flag.
"""

from __future__ import annotations

import base64
import json

from rmsp.config import settings

MOD_ID = "rmsp"
MINIMUM_GAME_VERSION = "1.8.0"

COUNTRY_FLAGS = {
    "BR": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 513 342">'
        '<path fill="#009C3B" d="M0 0h513v342H0z"/>'
        '<path fill="#FFDF00" d="M256.5 36 477 171 256.5 306 36 171z"/>'
        '<circle fill="#002776" cx="256.5" cy="171" r="72"/>'
        '<path fill="none" stroke="#FFF" stroke-width="12" d="M186 156q72-20 140 32"/>'
        "</svg>"
    ),
}

FLAG_PATCH = """\
  const flag = %(flag)s;
  const code = %(code)s;
  const placeholderSelector = 'div[style*="font-size: 0.5rem"]';
  const replacePlaceholders = (root) => {
    const candidates = root.matches?.(placeholderSelector)
      ? [root]
      : root.querySelectorAll?.(placeholderSelector) ?? [];
    for (const element of candidates) {
      if (element.textContent !== code || element.firstElementChild) continue;
      element.removeAttribute("style");
      element.innerHTML = flag;
    }
  };
  replacePlaceholders(document.documentElement);
  new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (node.nodeType === Node.ELEMENT_NODE) replacePlaceholders(node);
      }
    }
  }).observe(document.documentElement, { childList: true, subtree: true });
"""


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


def flag_patch(country: str) -> str:
    flag = COUNTRY_FLAGS.get(country)
    if flag is None:
        return ""
    styled_flag = flag.replace("<svg ", '<svg style="display: block; width: 100%; height: 100%;" ')
    return FLAG_PATCH % {"flag": json.dumps(styled_flag), "code": json.dumps(country)}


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
        f"{flag_patch(settings.country)}"
        "})();\n"
    )
