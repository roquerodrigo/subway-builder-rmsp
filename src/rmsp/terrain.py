"""Elevation tiles for the game's 3D terrain (``terrain_dem.pmtiles``).

With 3D terrain turned on, the game drapes the map over Terrarium-encoded 256 px PNG tiles
from zoom 6 to 13 that it serves from the city's ``terrain_dem.pmtiles``; a city without
them stays flat. The tiles covering the bbox are downloaded once into the sources folder,
packed into an MBTiles database and converted to PMTiles.
"""

from __future__ import annotations

import logging
import sqlite3
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mercantile

from rmsp import external
from rmsp.config import settings

log = logging.getLogger(__name__)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def covering_tiles() -> list[mercantile.Tile]:
    west, south, east, north = settings.bbox
    zooms = range(settings.terrain_minzoom, settings.terrain_maxzoom + 1)
    return list(mercantile.tiles(west, south, east, north, zooms))


def _cached_tile(tile: mercantile.Tile, cache_dir: Path) -> Path:
    path = cache_dir / str(tile.z) / str(tile.x) / f"{tile.y}.png"
    if path.exists():
        return path
    url = settings.terrain_tiles_url.format(z=tile.z, x=tile.x, y=tile.y)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        data = response.read()
    if not data.startswith(PNG_SIGNATURE):
        raise RuntimeError(f"terrain tile {tile} is not a PNG")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _write_mbtiles(tiles: list[mercantile.Tile], cache_dir: Path, mbtiles: Path) -> None:
    mbtiles.unlink(missing_ok=True)
    west, south, east, north = settings.bbox
    connection = sqlite3.connect(mbtiles)
    try:
        connection.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        connection.execute(
            "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, "
            "tile_row INTEGER, tile_data BLOB)"
        )
        connection.executemany(
            "INSERT INTO metadata VALUES (?, ?)",
            [
                ("name", f"{settings.code} terrain"),
                ("format", "png"),
                ("type", "baselayer"),
                ("encoding", "terrarium"),
                ("minzoom", str(settings.terrain_minzoom)),
                ("maxzoom", str(settings.terrain_maxzoom)),
                ("bounds", f"{west},{south},{east},{north}"),
            ],
        )
        connection.executemany(
            "INSERT INTO tiles VALUES (?, ?, ?, ?)",
            (
                (tile.z, tile.x, 2**tile.z - 1 - tile.y, _cached_tile(tile, cache_dir).read_bytes())
                for tile in tiles
            ),
        )
        connection.commit()
    finally:
        connection.close()


def generate() -> Path:
    """Download the elevation tiles and write ``data/tiles/terrain_dem.pmtiles``."""
    settings.ensure_dirs()
    tiles = covering_tiles()
    cache_dir = settings.sources_dir / "terrain"
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda tile: _cached_tile(tile, cache_dir), tiles))
    mbtiles = settings.sources_dir / "terrain_dem.mbtiles"
    _write_mbtiles(tiles, cache_dir, mbtiles)
    output = settings.tiles_dir / "terrain_dem.pmtiles"
    output.unlink(missing_ok=True)
    external.run(["pmtiles", "convert", mbtiles, output])
    log.info("terrain: %d tiles -> %s (%.1f MB)", len(tiles), output, output.stat().st_size / 1e6)
    return output
