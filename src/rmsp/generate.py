"""Generate the non-demand game files via `depot` (the official SBM map-making library).

`depot.maps.MapGen` produces roads, the buildings index (``buildings_index.bin``, the only
form game 1.8 reads), airports, the ocean-depth index and the PMTiles
basemap from an OSM PBF + Overture buildings. This module builds a MapGen from
:data:`~rmsp.config.settings`, runs the base+tiles steps, then **collects** the outputs
(gzipping the plain ones) into ``data/build/`` and ``data/tiles/`` so the demand pipeline,
``validate`` and ``publish`` (the Railyard map bundle) find them where they already look.

Demand is downloaded from the demand-data release (:mod:`rmsp.demand`) and routed by
:mod:`rmsp.routing` — depot does not do demand.

depot requires several CLI tools on PATH (node, mapshaper, osmium, java, tippecanoe,
tile-join, sqlite3, jq, pmtiles, planetiler.jar); its constructor raises if any is missing.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
from pathlib import Path

from rmsp import building_index, tile_layers
from rmsp.config import settings

log = logging.getLogger(__name__)


def _game_map_generator_class():
    from depot.maps import MapGen

    class GameMapGenerator(MapGen):
        """depot's MapGen adjusted to the layers game 1.8 reads.

        The building tiles keep the per-building ``id``, and the ``parks``/``airports``
        layers are added to depot's base tiles right before the buildings are merged in."""

        def _run_command(self, cmd, cwd=None):
            if isinstance(cmd, list) and cmd[:1] == ["tippecanoe"] and "--layer=buildings" in cmd:
                cmd = [*cmd, "--include=id"]
            if isinstance(cmd, list) and cmd[:1] == ["tile-join"]:
                base_tiles = [arg for arg in cmd if str(arg).endswith("-fixed.mbtiles")]
                if base_tiles:
                    labels = tile_layers.airport_labels(settings.pbf_clip, settings.sources_dir)
                    tile_layers.add_game_layers(Path(base_tiles[0]), labels)
            return super()._run_command(cmd, cwd=cwd)

    return GameMapGenerator


def _mapgen(verbose: bool):
    """Construct the map generator from settings. depot writes to ``<outputdir>/<CODE>/``."""
    settings.ensure_dirs()
    if not settings.pbf.exists():
        raise RuntimeError(f"missing {settings.pbf} — run `rmsp sources` first")
    return _game_map_generator_class()(
        city=settings.code,
        bbox=list(settings.bbox),
        osmpbf=str(settings.pbf),
        outputdir=str(settings.data_dir),
        maxzoom=settings.maxzoom,
        ncores=settings.n_build_workers(),
        building_index_filter_size=settings.bldg_area_min_m2,
        building_index_simplification=settings.building_index_simplification,
        max_building_tile_size=settings.max_building_tile_kb or None,  # 0 -> None (no cap)
        create_building_foundations=settings.create_building_foundations,
        create_ocean_foundations=settings.create_ocean_foundations,
        cities=settings.label_cities,
        suburbs=settings.label_suburbs,
        neighborhoods=settings.label_neighborhoods,
        RAM=settings.mapshaper_ram_gb,
        verb=verbose,
    )


def _exterior_area_m2(geometry: dict) -> float:
    coordinates = geometry["coordinates"]
    ring = coordinates[0][0] if geometry["type"] == "MultiPolygon" else coordinates[0]
    doubled_area = 0.0
    for i in range(len(ring) - 1):
        doubled_area += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return abs(doubled_area) * 0.5 * settings.m_per_deg_lat * settings.m_per_deg_lng


def _prefilter_buildings(src: Path) -> Path:
    """Drop sub-``bldg_prefilter_m2`` structures and number the rest.

    Overture emits ~7M tiny features for the whole metro and mapshaper's ``-clean`` OOMs on
    them; a guard threshold under ``bldg_area_min_m2`` leaves depot's own filter to make the
    final cut. Each kept building gets a numeric ``id`` (replacing Overture's string id),
    shared by the buildings index and the building tiles. Streams one feature per line.
    """
    dst = src.with_name("buildings_prefiltered.geojson")
    kept = total = 0
    with open(src, encoding="utf-8") as fin, open(dst, "w", encoding="utf-8") as fout:
        fout.write('{"type":"FeatureCollection","name":"buildings","features":[\n')
        for line in fin:
            text = line.strip().rstrip(",")
            if not (text.startswith("{") and '"Feature"' in text[:40]):
                continue
            total += 1
            try:
                feature = json.loads(text)
                area = _exterior_area_m2(feature["geometry"])
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                continue
            if area < settings.bldg_prefilter_m2:
                continue
            kept += 1
            properties = feature.get("properties") or {}
            feature["properties"] = {
                "id": kept,
                "height": properties.get("height"),
                "name": properties.get("name"),
            }
            if kept > 1:
                fout.write(",\n")
            fout.write(json.dumps(feature, ensure_ascii=False, separators=(",", ":")))
        fout.write("\n]}\n")
    log.info(
        "pre-filtered buildings: kept %d / %d (>= %.0f m²) -> %s",
        kept,
        total,
        settings.bldg_prefilter_m2,
        dst.name,
    )
    return dst


def _add_building_ids() -> None:
    city_dir = settings.data_dir / settings.code
    building_index.add_heights_and_ids(
        city_dir / "buildings_cleaned.json",
        city_dir / "buildings_index.bin",
        settings.build_dir / "building_tags.json.gz",
    )


def _gzip_to(src: Path, dst: Path) -> None:
    with open(src, "rb") as f_in, gzip.open(dst, "wb", compresslevel=6) as f_out:
        shutil.copyfileobj(f_in, f_out)


def _collect_gzipped(city_dir: Path, build_dir: Path, name: str) -> None:
    """Take depot's own ``<name>.gz`` when it wrote one, else gzip the plain file.

    depot 1.2.4 gzips the buildings index itself; roads and runways still come out plain.
    """
    already_gzipped = city_dir / f"{name}.gz"
    if already_gzipped.exists():
        shutil.copy2(already_gzipped, build_dir / already_gzipped.name)
    else:
        _gzip_to(city_dir / name, build_dir / f"{name}.gz")


def _collect() -> None:
    """Move depot's ``data/<CODE>/`` outputs into build_dir/tiles_dir (gzipping plain ones)."""
    city_dir = settings.data_dir / settings.code
    build_dir = settings.build_dir
    for name in ("roads.geojson", "runways_taxiways.geojson"):
        _collect_gzipped(city_dir, build_dir, name)
    # depot only ever writes these gzipped.
    for name in ("buildings_index.bin.gz", "ocean_depth_index.json.gz"):
        src = city_dir / name
        if src.exists():
            shutil.copy2(src, build_dir / name)
        else:
            log.warning("depot did not produce %s — skipping", name)
    pmtiles = f"{settings.code}.pmtiles"
    shutil.copy2(city_dir / pmtiles, settings.tiles_dir / pmtiles)


def generate_base(verbose: bool = False) -> None:
    """Run depot end-to-end for the non-demand files, then collect the outputs.

    Equivalent to ``MapGen.run_all()`` (extract -> buildings -> roads/aeroways -> pmtiles
    -> labels) followed by the collect step. Produces in ``data/build/``:
    ``buildings_index.bin.gz``, ``roads.geojson.gz``,
    ``runways_taxiways.geojson.gz``, ``ocean_depth_index.json.gz``; and
    ``data/tiles/<CODE>.pmtiles``.
    """
    g = _mapgen(verbose)
    g.extract_base_data()
    raw = settings.data_dir / settings.code / "buildings.geojson"
    if not raw.exists():
        g._fetch_overture_buildings()
        raw = Path(g.buildings_geojson)
    g.buildings_geojson = str(_prefilter_buildings(raw))
    g.process_buildings()
    _add_building_ids()
    g.process_roads_and_aeroways()
    g.generate_pmtiles()
    g.add_labels()
    _collect()
    log.info("generated base files -> %s + %s", settings.build_dir, settings.tiles_dir)
