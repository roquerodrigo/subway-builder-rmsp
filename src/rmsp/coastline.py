"""Water bodies for the schematic network diagram (``coastline.geojson``).

The game's force-directed schematic draws the city's water behind the lines from
``coastline.geojson``, a feature collection of ``water`` polygons; without it the water
toggle switches itself off. The sea and the reservoirs come from depot's ocean foundations,
the rivers and lakes from OSM; the union is simplified and the slivers are dropped.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections.abc import Iterable
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from rmsp import external
from rmsp.config import settings

log = logging.getLogger(__name__)

OSM_WATER_FILTERS = ("wr/natural=water", "wr/waterway=riverbank", "wr/landuse=reservoir")


def square_metres(polygon: BaseGeometry) -> float:
    return polygon.area * settings.m_per_deg_lat * settings.m_per_deg_lng


def water_features(geometries: Iterable[BaseGeometry]) -> list[dict]:
    """One simplified ``water`` feature per merged water body at least the minimum area."""
    merged = unary_union([geometry.buffer(0) for geometry in geometries])
    simplified = merged.simplify(settings.coastline_simplify_degrees, preserve_topology=True)
    parts = simplified.geoms if isinstance(simplified, MultiPolygon) else [simplified]
    features = []
    for part in parts:
        if not isinstance(part, Polygon) or part.is_empty:
            continue
        area = square_metres(part)
        if area < settings.coastline_minimum_area_m2:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {"type": "water", "area": round(area)},
                "geometry": mapping(MultiPolygon([part])),
            }
        )
    return sorted(features, key=lambda feature: -feature["properties"]["area"])


def _ocean_geometries(path: Path) -> list[BaseGeometry]:
    return [shape(feature["geometry"]) for feature in json.loads(path.read_text())["features"]]


def _osm_water_geometries(pbf: Path, work_dir: Path) -> list[BaseGeometry]:
    filtered = work_dir / "water.osm.pbf"
    exported = work_dir / "water.geojsonseq"
    external.run(["osmium", "tags-filter", pbf, *OSM_WATER_FILTERS, "-o", filtered, "--overwrite"])
    external.run(
        [
            "osmium",
            "export",
            filtered,
            "-f",
            "geojsonseq",
            "--geometry-types=polygon",
            "-o",
            exported,
            "--overwrite",
        ]
    )
    geometries = []
    with open(exported, encoding="utf-8") as lines:
        for line in lines:
            line = line.strip("\x1e \n")
            if line:
                geometries.append(shape(json.loads(line)["geometry"]))
    return geometries


def generate() -> Path:
    settings.ensure_dirs()
    ocean = _ocean_geometries(settings.data_dir / settings.code / "ocean_foundations.geojson")
    osm_water = _osm_water_geometries(settings.pbf_clip, settings.sources_dir)
    features = water_features([*ocean, *osm_water])
    output = settings.build_dir / "coastline.geojson.gz"
    with gzip.open(output, "wt", encoding="utf-8", compresslevel=6) as file:
        json.dump(
            {"type": "FeatureCollection", "features": features},
            file,
            separators=(",", ":"),
        )
    log.info(
        "coastline: %d water bodies from %d ocean + %d OSM polygons -> %s",
        len(features),
        len(ocean),
        len(osm_water),
        output,
    )
    return output
