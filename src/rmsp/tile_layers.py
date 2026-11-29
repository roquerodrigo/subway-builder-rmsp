"""The ``parks`` and ``airports`` tile layers the game's map style reads.

depot keeps parks and aerodromes inside its ``landuse`` layer, which the game ignores, so
the city drew neither and showed no airport names. This step copies them into the layers
the style expects: ``parks`` with each piece's ``area`` (the style splits large and small
parks at 100 000 m²) and ``airports`` with ``aeroway=aerodrome``, plus one named point per
aerodrome with an IATA code for the airport labels. It rewrites depot's tile database in
place, before the building tiles are merged in.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import mapbox_vector_tile
import mercantile
from shapely.geometry import shape

from rmsp import external
from rmsp.config import settings

log = logging.getLogger(__name__)

EXTENT = 4096
EQUATOR_M = 40_075_016.686
LABEL_ZOOMS = range(8, 16)


@dataclass(frozen=True)
class AirportLabel:
    name: str
    longitude: float
    latitude: float


def is_labelled_airport(tags: dict) -> bool:
    """Named aerodromes with an IATA code: airports, not the ICAO-only private airstrips."""
    return tags.get("aeroway") == "aerodrome" and bool(tags.get("name")) and bool(tags.get("iata"))


def airport_labels(pbf: Path, work_dir: Path) -> list[AirportLabel]:
    """One label point per IATA-coded OSM aerodrome in the clipped PBF."""
    filtered = work_dir / "aerodromes.osm.pbf"
    exported = work_dir / "aerodromes.geojsonseq"
    external.run(
        ["osmium", "tags-filter", pbf, "nwr/aeroway=aerodrome", "-o", filtered, "--overwrite"]
    )
    external.run(["osmium", "export", filtered, "-f", "geojsonseq", "-o", exported, "--overwrite"])
    labels: dict[str, AirportLabel] = {}
    with open(exported, encoding="utf-8") as lines:
        for line in lines:
            line = line.strip("\x1e \n")
            if not line:
                continue
            feature = json.loads(line)
            if not is_labelled_airport(feature["properties"]):
                continue
            name = feature["properties"]["name"]
            if name in labels:
                continue
            point = shape(feature["geometry"]).representative_point()
            labels[name] = AirportLabel(name, point.x, point.y)
    return sorted(labels.values(), key=lambda label: label.name)


def square_metres_per_unit(zoom: int, y: int) -> float:
    latitude = mercantile.ul(0, y, zoom).lat + mercantile.ul(0, y + 1, zoom).lat
    metres_per_unit = EQUATOR_M / 2**zoom / EXTENT * math.cos(math.radians(latitude / 2))
    return metres_per_unit**2


def label_points(labels: list[AirportLabel], zoom: int, x: int, y: int) -> list[dict]:
    if zoom not in LABEL_ZOOMS:
        return []
    bounds = mercantile.xy_bounds(x, y, zoom)
    points = []
    for label in labels:
        px, py = mercantile.xy(label.longitude, label.latitude)
        if bounds.left <= px < bounds.right and bounds.bottom < py <= bounds.top:
            column = (px - bounds.left) / (bounds.right - bounds.left) * EXTENT
            row_from_bottom = (py - bounds.bottom) / (bounds.top - bounds.bottom) * EXTENT
            points.append(
                {
                    "geometry": {
                        "type": "Point",
                        "coordinates": [round(column), round(row_from_bottom)],
                    },
                    "properties": {"aeroway": "aerodrome", "name": label.name},
                }
            )
    return points


def with_game_layers(
    tile: bytes, zoom: int, x: int, y: int, labels: list[AirportLabel]
) -> bytes | None:
    """The tile with ``parks``/``airports`` added, or None when it has neither."""
    raw = zlib.decompress(tile)
    labels_here = label_points(labels, zoom, x, y)
    if not labels_here and b"park" not in raw and b"aerodrome" not in raw:
        return None
    decoded = mapbox_vector_tile.decode(raw)
    unit_area = square_metres_per_unit(zoom, y)
    parks, airports = [], list(labels_here)
    for feature in decoded.get("landuse", {}).get("features", []):
        kind = feature["properties"].get("kind")
        if kind == "park":
            area = shape(feature["geometry"]).area * unit_area
            parks.append({"geometry": feature["geometry"], "properties": {"area": round(area)}})
        elif kind == "aerodrome":
            airports.append(
                {"geometry": feature["geometry"], "properties": {"aeroway": "aerodrome"}}
            )
    if not parks and not airports:
        return None
    layers = [
        {"name": name, "features": layer["features"], "extent": layer.get("extent", EXTENT)}
        for name, layer in decoded.items()
    ]
    if parks:
        layers.append({"name": "parks", "features": parks, "extent": EXTENT})
    if airports:
        layers.append({"name": "airports", "features": airports, "extent": EXTENT})
    return zlib.compress(mapbox_vector_tile.encode(layers))


def _rewrite(
    job: tuple[int, int, int, bytes, list[AirportLabel]],
) -> tuple[int, int, int, bytes | None]:
    zoom, column, row, tile, labels = job
    y = 2**zoom - 1 - row
    return zoom, column, row, with_game_layers(tile, zoom, column, y, labels)


def _register_layers(connection: sqlite3.Connection) -> None:
    row = connection.execute("SELECT value FROM metadata WHERE name = 'json'").fetchone()
    if not row:
        return
    metadata = json.loads(row[0])
    layers = [
        layer
        for layer in metadata.get("vector_layers", [])
        if layer["id"] not in {"parks", "airports"}
    ]
    layers.append(
        {"id": "parks", "minzoom": 0, "maxzoom": settings.maxzoom, "fields": {"area": "Number"}}
    )
    layers.append(
        {
            "id": "airports",
            "minzoom": 0,
            "maxzoom": settings.maxzoom,
            "fields": {"aeroway": "String", "name": "String"},
        }
    )
    metadata["vector_layers"] = layers
    connection.execute("UPDATE metadata SET value = ? WHERE name = 'json'", (json.dumps(metadata),))


def add_game_layers(mbtiles: Path, labels: list[AirportLabel]) -> None:
    connection = sqlite3.connect(mbtiles)
    try:
        rows = connection.execute(
            "SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles"
        ).fetchall()
        jobs = [(*row, labels) for row in rows]
        rewritten = 0
        with ProcessPoolExecutor(max_workers=settings.n_build_workers()) as pool:
            for zoom, column, row, tile in pool.map(_rewrite, jobs, chunksize=64):
                if tile is None:
                    continue
                connection.execute(
                    "UPDATE tiles SET tile_data = ? "
                    "WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
                    (tile, zoom, column, row),
                )
                rewritten += 1
        _register_layers(connection)
        connection.commit()
    finally:
        connection.close()
    log.info(
        "parks/airports layers: %d of %d tiles, %d airport labels",
        rewritten,
        len(rows),
        len(labels),
    )
