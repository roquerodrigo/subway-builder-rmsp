"""OSM tags of the indexed buildings (``building_tags.json``).

The game hands a building's tags to mods through its buildings API, keyed by the id the
index stores. The buildings come from Overture, which carries no OSM ids, so each OSM
building with a describing tag (name, amenity, shop, address…) is matched to the indexed
building that contains its interior point. A building with no OSM match keeps its Overture
name.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections.abc import Iterable, Iterator
from pathlib import Path

from shapely import STRtree
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry

from rmsp import building_index, external
from rmsp.config import settings

log = logging.getLogger(__name__)


def kept_tags(tags: dict) -> dict:
    return {key: value for key, value in tags.items() if key in settings.building_tag_keys}


def is_described(tags: dict) -> bool:
    return "building" in tags and any(key in tags for key in settings.building_describing_keys)


def merged(existing: dict, incoming: dict) -> dict:
    """``existing`` completed with the keys only ``incoming`` has; a named entry leads."""
    if "name" in incoming and "name" not in existing:
        existing, incoming = incoming, existing
    return {**incoming, **existing}


def match_tags(
    buildings: list[tuple[int, BaseGeometry]], osm_buildings: Iterable[tuple[dict, Point]]
) -> dict[int, dict]:
    """Tags per building id: each OSM building goes to the smallest indexed building that
    contains its interior point."""
    geometries = [geometry for _, geometry in buildings]
    tree = STRtree(geometries)
    tags_by_id: dict[int, dict] = {}
    for tags, point in osm_buildings:
        candidates = [int(i) for i in tree.query(point, predicate="within")]
        if not candidates:
            continue
        best = min(candidates, key=lambda i: geometries[i].area)
        building_id = buildings[best][0]
        tags_by_id[building_id] = merged(tags_by_id.get(building_id, {}), tags)
    return tags_by_id


def osm_buildings(pbf: Path, work_dir: Path) -> Iterator[tuple[dict, Point]]:
    """Described OSM buildings in the PBF, with their kept tags and an interior point."""
    buildings = work_dir / "buildings.osm.pbf"
    described = work_dir / "described_buildings.osm.pbf"
    exported = work_dir / "described_buildings.geojsonseq"
    external.run(["osmium", "tags-filter", pbf, "wr/building", "-o", buildings, "--overwrite"])
    external.run(
        [
            "osmium",
            "tags-filter",
            buildings,
            *(f"wr/{key}" for key in sorted(settings.building_describing_keys)),
            "-o",
            described,
            "--overwrite",
        ]
    )
    external.run(
        [
            "osmium",
            "export",
            described,
            "-f",
            "geojsonseq",
            "--geometry-types=polygon",
            "-o",
            exported,
            "--overwrite",
        ]
    )
    with open(exported, encoding="utf-8") as lines:
        for line in lines:
            line = line.strip("\x1e \n")
            if not line:
                continue
            feature = json.loads(line)
            if not is_described(feature["properties"]):
                continue
            try:
                point = shape(feature["geometry"]).representative_point()
            except Exception:
                continue
            yield kept_tags(feature["properties"]), point


def generate() -> Path:
    city_dir = settings.data_dir / settings.code
    features = building_index.indexed_features(
        city_dir / "buildings_cleaned.json", city_dir / "buildings_index.bin"
    )
    buildings = [
        (int(feature["properties"]["id"]), shape(feature["geometry"])) for feature in features
    ]
    tags_by_id = match_tags(buildings, osm_buildings(settings.pbf_clip, settings.sources_dir))
    for feature in features:
        name = feature["properties"].get("name")
        building_id = int(feature["properties"]["id"])
        if name and building_id not in tags_by_id:
            tags_by_id[building_id] = {"name": name}
    output = settings.build_dir / "building_tags.json.gz"
    with gzip.open(output, "wt", encoding="utf-8", compresslevel=6) as file:
        json.dump(
            {str(building_id): tags for building_id, tags in sorted(tags_by_id.items())},
            file,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    log.info(
        "building tags: %d buildings (%d named) -> %s",
        len(tags_by_id),
        sum(1 for tags in tags_by_id.values() if "name" in tags),
        output,
    )
    return output
