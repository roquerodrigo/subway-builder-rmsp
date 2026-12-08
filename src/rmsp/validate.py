"""Check the generated data files against the shipped-city structure."""

from __future__ import annotations

import gzip
import logging
import struct
from pathlib import Path

from rmsp import geojson
from rmsp.config import settings
from rmsp.walk_graph import WalkGraphBinary

log = logging.getLogger(__name__)

# depot's buildings_index.bin header: little-endian magic "SBBI" + version byte.
_BIN_MAGIC = 0x49424253
_BIN_VERSION = 1


def _load(name: str):
    return geojson.read_json_gz(settings.build_dir / name)


def validate() -> bool:
    ok = True
    checks: list[tuple[bool, str]] = []

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        ok = ok and cond
        checks.append((bool(cond), msg))

    # Non-demand files come from depot, so validate their game-schema essentials without
    # asserting RMSP-specific property choices (roadClass naming, exact key sets, ...).
    r = _load("roads.geojson.gz")
    check(r["type"] == "FeatureCollection" and bool(r["features"]), "roads: non-empty FC")
    check(r["features"][0]["geometry"]["type"] == "LineString", "roads: LineString")

    binp: Path = settings.build_dir / "buildings_index.bin.gz"
    check(binp.exists(), "buildings.bin: present")
    if binp.exists():
        with gzip.open(binp, "rb") as f:
            head = f.read(6)
        magic, ver, flags = struct.unpack("<IBB", head)
        check(magic == _BIN_MAGIC and ver == _BIN_VERSION, "buildings.bin: header magic+version")
        check(flags & 3 == 3, "buildings.bin: heights and ids")

    walk_path = settings.build_dir / "walk_graph.bin.gz"
    check(walk_path.exists(), "walk graph: present")
    if walk_path.exists():
        walk_data = gzip.decompress(walk_path.read_bytes())
        walk_header = WalkGraphBinary.read_header(walk_data)
        check(walk_header.version == WalkGraphBinary.VERSION, "walk graph: version")
        check(
            WalkGraphBinary.expected_size(walk_header) == len(walk_data),
            f"walk graph: size matches header ({walk_header.node_count} nodes)",
        )

    coastline = _load("coastline.geojson.gz")
    check(
        coastline["type"] == "FeatureCollection"
        and bool(coastline["features"])
        and all(f["geometry"]["type"] == "MultiPolygon" for f in coastline["features"]),
        f"coastline: {len(coastline['features'])} water MultiPolygons",
    )

    terrain_path = settings.tiles_dir / "terrain_dem.pmtiles"
    terrain_ok = terrain_path.exists()
    if terrain_ok:
        with open(terrain_path, "rb") as file:
            terrain_ok = file.read(7) == b"PMTiles"
    check(terrain_ok, "terrain: terrain_dem.pmtiles present")

    preview_path = settings.build_dir / "preview.webp"
    preview_header = preview_path.read_bytes()[:12] if preview_path.exists() else b""
    check(
        preview_header[:4] == b"RIFF" and preview_header[8:12] == b"WEBP",
        "preview: preview.webp present",
    )

    o = _load("ocean_depth_index.json.gz")
    check(set(o) >= {"cs", "bbox", "grid", "cells", "depths", "stats"}, "water: keys")

    a = _load("runways_taxiways.geojson.gz")
    check(a["type"] == "FeatureCollection", "airports: FeatureCollection")
    if a["features"]:
        check(
            a["features"][0]["geometry"]["type"] in {"Polygon", "MultiPolygon"},
            "airports: (Multi)Polygon",
        )

    d = _load("demand_data.json.gz")
    check(set(d) == {"points", "pops"}, "demand: {points,pops}")
    check(
        set(d["points"][0]) == {"id", "location", "jobs", "residents", "popIds"},
        "demand: point keys",
    )
    pop0 = d["pops"][0]
    req = {"id", "size", "residenceId", "jobId", "drivingSeconds", "drivingDistance"}
    check(set(pop0) == req, "demand: pop keys")
    ids = {p["id"] for p in d["points"]}
    bad = [pp for pp in d["pops"] if pp["residenceId"] not in ids or pp["jobId"] not in ids]
    check(not bad, f"demand: pop ids resolve ({len(bad)} bad)")
    allpop = {pp["id"] for pp in d["pops"]}
    linked = {pid for p in d["points"] for pid in p["popIds"]}
    check(linked <= allpop, "demand: point.popIds reference real pops")

    for passed, msg in checks:
        log.info("  %s  %s", "OK " if passed else "FAIL", msg)
    log.info("%s", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return ok
