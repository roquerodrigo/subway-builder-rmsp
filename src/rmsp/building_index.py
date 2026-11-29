"""Per-building ids and heights in the game's buildings index, plus the building tags.

depot writes ``buildings_index.bin`` without the optional sections. Game 1.8 reads two of
them: the heights and the ids it records when track construction demolishes a building
(``demolishedOsmIds``). With ids, a demolished building stops colliding and the 3D layer
hides it through the tiles' matching ``id`` property; without them it keeps coming back.
Ids are assigned in the buildings pre-filter, so the index and the tiles share them.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import struct
from collections.abc import Iterable
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, shape

log = logging.getLogger(__name__)

HEADER = struct.Struct("<IBBHIIIIIIII")
HEIGHTS_FLAG = 1
IDS_FLAG = 2
DEFAULT_HEIGHT_M = 4.0


def _rounded(value: float) -> float:
    return math.floor(value * 100000.0 + 0.5) / 100000.0


def _align8(offset: int) -> int:
    return (offset + 7) & ~7


def indexed_bounds(geometry: dict) -> tuple[float, float, float, float] | None:
    """The bounds depot stores for a feature: its largest polygon part, rounded."""
    try:
        polygon = shape(geometry)
    except Exception:
        return None
    if polygon.is_empty:
        return None
    if isinstance(polygon, MultiPolygon):
        polygon = max(polygon.geoms, key=lambda part: part.area)
    if not isinstance(polygon, Polygon):
        return None
    min_x, min_y, max_x, max_y = polygon.bounds
    return _rounded(min_x), _rounded(min_y), _rounded(max_x), _rounded(max_y)


class BuildingIndexBinary:
    """Reads and extends a version 1 ``SBBI`` buildings index."""

    def __init__(self, data: bytes) -> None:
        self.data = bytearray(data)
        fields = HEADER.unpack_from(self.data)
        self.flags = fields[2]
        self.building_count, self.cols, self.rows = fields[4], fields[5], fields[6]
        self.total_rings, self.total_coords = fields[7], fields[8]
        self.non_empty_cells, self.total_cell_refs = fields[9], fields[10]

    def bounds(self, building: int) -> tuple[float, float, float, float]:
        return struct.unpack_from("<4d", self.data, 88 + building * 32)

    def core_size(self) -> int:
        count = self.building_count
        offset = _align8(88 + count * 32 + count * 4)
        offset = _align8(offset + (count + 1) * 4 + (self.total_rings + 1) * 4)
        offset += self.total_coords * 16
        offset += (self.rows + 1) * 4 + self.non_empty_cells * 4
        offset += (self.non_empty_cells + 1) * 4 + self.total_cell_refs * 4
        return offset

    def with_heights_and_ids(self, heights: list[float], ids: list[int]) -> bytes:
        if len(heights) != self.building_count or len(ids) != self.building_count:
            raise ValueError("one height and one id per building are required")
        body = bytearray(self.data[: self.core_size()])
        body.extend(bytes(_align8(len(body)) - len(body)))
        body.extend(struct.pack(f"<{len(heights)}f", *heights))
        body.extend(bytes(_align8(len(body)) - len(body)))
        body.extend(struct.pack(f"<{len(ids) + 1}I", *range(len(ids) + 1)))
        body.extend(bytes(_align8(len(body)) - len(body)))
        body.extend(struct.pack(f"<{len(ids)}d", *ids))
        body[5] = (self.flags | HEIGHTS_FLAG | IDS_FLAG) & 0xFF
        struct.pack_into("<I", body, 36, len(ids))
        return bytes(body)


def match_features(index: BuildingIndexBinary, features: Iterable[dict]) -> list[dict]:
    """The cleaned feature behind each indexed building, in index order.

    depot skips features it cannot index, so a feature is taken when its bounds equal the
    next building's bounds and passed over otherwise."""
    matched: list[dict] = []
    for feature in features:
        if len(matched) == index.building_count:
            break
        geometry = feature.get("geometry")
        if not geometry or indexed_bounds(geometry) != index.bounds(len(matched)):
            continue
        matched.append(feature)
    if len(matched) != index.building_count:
        raise RuntimeError(f"matched {len(matched)} of {index.building_count} indexed buildings")
    return matched


def _height(properties: dict) -> float:
    try:
        height = float(properties.get("height") or 0)
    except (TypeError, ValueError):
        height = 0.0
    return height if height > 0 else DEFAULT_HEIGHT_M


def add_heights_and_ids(cleaned_geojson: Path, index_path: Path, tags_path: Path) -> None:
    """Rewrite ``index_path`` (and its ``.gz``) with heights and ids; write the tags."""
    index = BuildingIndexBinary(index_path.read_bytes())
    features = json.loads(cleaned_geojson.read_text(encoding="utf-8"))["features"]
    matched = match_features(index, features)
    ids = [int(feature["properties"]["id"]) for feature in matched]
    heights = [_height(feature["properties"]) for feature in matched]
    data = index.with_heights_and_ids(heights, ids)
    index_path.write_bytes(data)
    Path(f"{index_path}.gz").write_bytes(gzip.compress(data, compresslevel=6))
    tags = {
        str(feature["properties"]["id"]): {"name": feature["properties"]["name"]}
        for feature in matched
        if feature["properties"].get("name")
    }
    with gzip.open(tags_path, "wt", encoding="utf-8", compresslevel=6) as file:
        json.dump(tags, file, ensure_ascii=False, separators=(",", ":"))
    log.info("buildings index: %d ids + heights, %d named buildings", len(ids), len(tags))
