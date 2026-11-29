"""Package and install the city: the mod plus the data files the game reads from disk.

The release ZIP mirrors the game's data folder, so extracting it there installs the map:

    mods/rmsp/manifest.json, mods/rmsp/index.js
    cities/data/<CODE>/demand_data.json.gz, buildings_index.bin.gz, walk_graph.bin.gz, ...
    cities/data/<CODE>/tiles.pmtiles (+ foundations.pmtiles)

The game serves ``cities/data/<CODE>/`` for any registered city, so no tile server and no
Railyard are involved.
"""

from __future__ import annotations

import json
import logging
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from rmsp import game_mod
from rmsp.config import PROJECT_ROOT, settings

log = logging.getLogger(__name__)

DATA_FILES = (
    "demand_data.json.gz",
    "buildings_index.bin.gz",
    "walk_graph.bin.gz",
    "roads.geojson.gz",
    "runways_taxiways.geojson.gz",
)
OPTIONAL_DATA_FILES = (
    "ocean_depth_index.json.gz",
    "building_tags.json.gz",
    "coastline.geojson.gz",
)
RAILYARD_MARKER = ".railyard_asset"


@dataclass(frozen=True)
class PackagedFile:
    source: Path | None
    destination: str
    content: str | None = None


def simulated_population() -> int:
    """Σ ``pop.size`` of the built demand: what the game simulates, not the census."""
    path = settings.build_dir / "demand_data.json"
    if not path.exists():
        raise RuntimeError(f"missing {path} — run `rmsp demand` / `rmsp routes` first")
    return sum(pop["size"] for pop in json.loads(path.read_text())["pops"])


def _tile_files() -> list[PackagedFile]:
    city_dir = f"cities/data/{settings.code}"
    tiles = settings.tiles_dir / f"{settings.code}.pmtiles"
    if not tiles.exists():
        raise RuntimeError(f"missing {tiles} — run `rmsp generate` first")
    files = [PackagedFile(tiles, f"{city_dir}/tiles.pmtiles")]
    optional_tiles = {
        f"{settings.code}_foundations.pmtiles": "foundations.pmtiles",
        "terrain_dem.pmtiles": "terrain_dem.pmtiles",
    }
    for source_name, destination_name in optional_tiles.items():
        source = settings.tiles_dir / source_name
        if source.exists():
            files.append(PackagedFile(source, f"{city_dir}/{destination_name}"))
        else:
            log.warning("optional %s not built — skipping", source_name)
    return files


def _preview() -> bytes | None:
    path = settings.build_dir / "preview.webp"
    if not path.exists():
        log.warning("optional preview.webp not built — the city shows no preview")
        return None
    return path.read_bytes()


def packaged_files(version: str) -> list[PackagedFile]:
    population = settings.population or simulated_population()
    mod_dir = f"mods/{game_mod.MOD_ID}"
    city_dir = f"cities/data/{settings.code}"
    files = [
        PackagedFile(
            None, f"{mod_dir}/manifest.json", json.dumps(game_mod.manifest(version), indent=2)
        ),
        PackagedFile(None, f"{mod_dir}/index.js", game_mod.script(population, _preview())),
    ]
    for name in DATA_FILES:
        source = settings.build_dir / name
        if not source.exists():
            raise RuntimeError(f"missing {source} — run `rmsp all` first")
        files.append(PackagedFile(source, f"{city_dir}/{name}"))
    for name in OPTIONAL_DATA_FILES:
        source = settings.build_dir / name
        if source.exists():
            files.append(PackagedFile(source, f"{city_dir}/{name}"))
        else:
            log.warning("optional %s not built — skipping", name)
    return files + _tile_files()


def bundle(version: str) -> Path:
    """Write ``dist/<CODE>-<version>.zip``, laid out like the game's data folder."""
    settings.dist_dir.mkdir(parents=True, exist_ok=True)
    zip_path = settings.dist_dir / f"{settings.code}-{version}.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for file in packaged_files(version):
            if file.source is None:
                archive.writestr(file.destination, file.content or "", zipfile.ZIP_DEFLATED)
            else:
                archive.write(file.source, file.destination, zipfile.ZIP_STORED)
    log.info(
        "bundle -> %s (%.1f MB)",
        zip_path.relative_to(PROJECT_ROOT),
        zip_path.stat().st_size / 1e6,
    )
    return zip_path


def install(version: str, game_data_dir: Path | None = None) -> Path:
    """Copy the mod and the data files into the game's data folder."""
    root = game_data_dir or settings.game_data_dir
    if not root.is_dir():
        raise RuntimeError(f"game data folder not found: {root} (set RMSP_GAME_DATA_DIR)")
    city_dir = root / "cities" / "data" / settings.code
    if (city_dir / RAILYARD_MARKER).exists():
        raise RuntimeError(
            f"{city_dir} was installed by Railyard — uninstall {settings.code} there first"
        )
    if city_dir.exists():
        shutil.rmtree(city_dir)
    for file in packaged_files(version):
        destination = root / file.destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        if file.source is None:
            destination.write_text(file.content or "", encoding="utf-8")
        else:
            shutil.copyfile(file.source, destination)
    log.info("installed %s %s -> %s", settings.code, version, root)
    return root
