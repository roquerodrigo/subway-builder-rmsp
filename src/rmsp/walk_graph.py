"""Pedestrian network the game walks commuters on (``walk_graph.bin.gz``).

Game 1.8 reads an optional per-city walk graph and routes every walk to and from a
station along it; without one, walks fall back to straight lines. The file is the game's
``SBWG`` version 1 binary: node coordinates, a CSR adjacency where each undirected edge
appears once per endpoint, the edge lengths in metres and each edge's interior geometry.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import struct
from array import array
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from rmsp import external
from rmsp.config import settings

log = logging.getLogger(__name__)

COORDINATE_SCALE = 10_000_000
EARTH_RADIUS_M = 6_371_008.8

Coordinate = tuple[int, int]


class WalkEdge(NamedTuple):
    start: int
    end: int
    length_m: float
    interior: list[Coordinate]


@dataclass
class WalkGraph:
    nodes: list[Coordinate] = field(default_factory=list)
    edges: list[WalkEdge] = field(default_factory=list)


class WalkGraphHeader(NamedTuple):
    version: int
    node_count: int
    edge_count: int
    geometry_coordinate_count: int
    bbox: tuple[float, float, float, float]


def scaled(coordinate: Iterable[float]) -> Coordinate:
    longitude, latitude = coordinate
    return round(longitude * COORDINATE_SCALE), round(latitude * COORDINATE_SCALE)


def segment_length_m(start: Coordinate, end: Coordinate) -> float:
    longitude_1, latitude_1, longitude_2, latitude_2 = (
        math.radians(value / COORDINATE_SCALE) for value in (*start, *end)
    )
    haversine = (
        math.sin((latitude_2 - latitude_1) / 2) ** 2
        + math.cos(latitude_1)
        * math.cos(latitude_2)
        * math.sin((longitude_2 - longitude_1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(haversine))


class WalkGraphBuilder:
    """Turns walkable polylines into a graph whose nodes are the shared vertices.

    A vertex becomes a node when two lines meet there or a line ends there; the vertices in
    between become the edge's interior geometry. Components smaller than
    ``minimum_component_nodes`` are dropped so demand points never snap onto an island.
    """

    def __init__(self, minimum_component_nodes: int = 1) -> None:
        self.minimum_component_nodes = minimum_component_nodes
        self._lines: list[array] = []
        self._vertex_usage: Counter[Coordinate] = Counter()

    def add_line(self, coordinates: Iterable[Iterable[float]]) -> None:
        vertices: list[Coordinate] = []
        for coordinate in coordinates:
            vertex = scaled(coordinate)
            if not vertices or vertex != vertices[-1]:
                vertices.append(vertex)
        if len(vertices) < 2:
            return
        self._vertex_usage.update(vertices)
        self._vertex_usage[vertices[0]] += 1
        self._vertex_usage[vertices[-1]] += 1
        self._lines.append(array("i", (value for vertex in vertices for value in vertex)))

    def build(self) -> WalkGraph:
        graph = WalkGraph()
        node_index: dict[Coordinate, int] = {}

        def node_of(vertex: Coordinate) -> int:
            index = node_index.get(vertex)
            if index is None:
                index = node_index[vertex] = len(graph.nodes)
                graph.nodes.append(vertex)
            return index

        for line in self._lines:
            vertices = [(line[i], line[i + 1]) for i in range(0, len(line), 2)]
            start, length = 0, 0.0
            interior: list[Coordinate] = []
            for position in range(1, len(vertices)):
                vertex = vertices[position]
                length += segment_length_m(vertices[position - 1], vertex)
                if self._vertex_usage[vertex] >= 2 or position == len(vertices) - 1:
                    first, second = node_of(vertices[start]), node_of(vertex)
                    if first != second:
                        graph.edges.append(WalkEdge(first, second, length, interior))
                    start, interior, length = position, [], 0.0
                else:
                    interior.append(vertex)
        return self._without_small_components(graph)

    def _without_small_components(self, graph: WalkGraph) -> WalkGraph:
        parent = list(range(len(graph.nodes)))

        def root(node: int) -> int:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        for edge in graph.edges:
            first, second = root(edge.start), root(edge.end)
            if first != second:
                parent[first] = second
        sizes = Counter(root(node) for node in range(len(graph.nodes)))
        kept_roots = {node for node, size in sizes.items() if size >= self.minimum_component_nodes}
        remap: dict[int, int] = {}
        pruned = WalkGraph()
        for node, coordinate in enumerate(graph.nodes):
            if root(node) in kept_roots:
                remap[node] = len(pruned.nodes)
                pruned.nodes.append(coordinate)
        for edge in graph.edges:
            if edge.start in remap:
                pruned.edges.append(edge._replace(start=remap[edge.start], end=remap[edge.end]))
        return pruned


class WalkGraphBinary:
    """The game's ``SBWG`` v1 layout (little-endian, 56-byte header)."""

    MAGIC = 0x47574253
    VERSION = 1
    HEADER = struct.Struct("<IBBHIII4x4d")

    @classmethod
    def encode(cls, graph: WalkGraph) -> bytes:
        node_count, edge_count = len(graph.nodes), len(graph.edges)
        geometry_count = sum(len(edge.interior) for edge in graph.edges)
        longitudes = [node[0] for node in graph.nodes] or [0]
        latitudes = [node[1] for node in graph.nodes] or [0]
        header = cls.HEADER.pack(
            cls.MAGIC,
            cls.VERSION,
            0,
            0,
            node_count,
            edge_count,
            geometry_count,
            min(longitudes) / COORDINATE_SCALE,
            min(latitudes) / COORDINATE_SCALE,
            max(longitudes) / COORDINATE_SCALE,
            max(latitudes) / COORDINATE_SCALE,
        )
        first_edge = [0] * (node_count + 1)
        for edge in graph.edges:
            first_edge[edge.start + 1] += 1
            first_edge[edge.end + 1] += 1
        for node in range(node_count):
            first_edge[node + 1] += first_edge[node]
        cursor = first_edge[:node_count]
        edge_target = array("I", bytes(8 * edge_count))
        edge_reference = array("I", bytes(8 * edge_count))
        geometry_offsets, geometry = array("I"), array("i")
        for edge_id, edge in enumerate(graph.edges):
            edge_target[cursor[edge.start]] = edge.end
            edge_reference[cursor[edge.start]] = edge_id << 1
            cursor[edge.start] += 1
            edge_target[cursor[edge.end]] = edge.start
            edge_reference[cursor[edge.end]] = edge_id << 1 | 1
            cursor[edge.end] += 1
            geometry_offsets.append(len(geometry) // 2)
            for vertex in edge.interior:
                geometry.extend(vertex)
        geometry_offsets.append(len(geometry) // 2)
        return b"".join(
            (
                header,
                array("i", (value for node in graph.nodes for value in node)).tobytes(),
                array("I", first_edge).tobytes(),
                edge_target.tobytes(),
                edge_reference.tobytes(),
                array("f", (edge.length_m for edge in graph.edges)).tobytes(),
                geometry_offsets.tobytes(),
                geometry.tobytes(),
            )
        )

    @classmethod
    def read_header(cls, data: bytes) -> WalkGraphHeader:
        magic, version, _, _, nodes, edges, geometry, *bbox = cls.HEADER.unpack_from(data)
        if magic != cls.MAGIC:
            raise ValueError(f"not a walk graph (magic 0x{magic:x})")
        return WalkGraphHeader(version, nodes, edges, geometry, tuple(bbox))

    @classmethod
    def expected_size(cls, header: WalkGraphHeader) -> int:
        nodes, edges, geometry = (
            header.node_count,
            header.edge_count,
            header.geometry_coordinate_count,
        )
        return (
            cls.HEADER.size
            + nodes * 8
            + (nodes + 1) * 4
            + edges * 20
            + (edges + 1) * 4
            + geometry * 8
        )


class WalkableWays:
    """OSM ways a commuter can walk along, read from the clipped PBF with osmium."""

    FOOT_ALLOWED = {"yes", "designated", "permissive"}

    def __init__(self, pbf: Path, work_dir: Path) -> None:
        self.pbf = pbf
        self.work_dir = work_dir

    def lines(self) -> Iterator[list[list[float]]]:
        for feature in self._features():
            if self.is_walkable(feature["properties"]):
                yield feature["geometry"]["coordinates"]

    @classmethod
    def is_walkable(cls, tags: dict[str, str]) -> bool:
        highway = tags.get("highway")
        foot = tags.get("foot")
        if foot == "no":
            return False
        if tags.get("access") in {"no", "private"} and foot not in cls.FOOT_ALLOWED:
            return False
        if highway in settings.walk_graph_foot_only_highways:
            return foot in cls.FOOT_ALLOWED
        if highway not in settings.walk_graph_highways:
            return False
        return tags.get("footway") not in settings.walk_graph_skipped_footways

    def _features(self) -> Iterator[dict]:
        filtered = self.work_dir / "walkable.osm.pbf"
        exported = self.work_dir / "walkable.geojsonseq"
        highways = ",".join(
            sorted(settings.walk_graph_highways | settings.walk_graph_foot_only_highways)
        )
        external.run(
            [
                "osmium",
                "tags-filter",
                self.pbf,
                f"w/highway={highways}",
                "-o",
                filtered,
                "--overwrite",
            ]
        )
        external.run(
            [
                "osmium",
                "export",
                filtered,
                "-f",
                "geojsonseq",
                "--geometry-types=linestring",
                "-o",
                exported,
                "--overwrite",
            ]
        )
        with open(exported, encoding="utf-8") as lines:
            for line in lines:
                line = line.strip("\x1e \n")
                if line:
                    yield json.loads(line)


def generate() -> Path:
    """Build ``data/build/walk_graph.bin.gz`` from the clipped OSM PBF."""
    if not settings.pbf_clip.exists():
        raise RuntimeError(f"missing {settings.pbf_clip} — run `rmsp sources` first")
    builder = WalkGraphBuilder(settings.walk_graph_minimum_component_nodes)
    for line in WalkableWays(settings.pbf_clip, settings.sources_dir).lines():
        builder.add_line(line)
    graph = builder.build()
    data = WalkGraphBinary.encode(graph)
    output = settings.build_dir / "walk_graph.bin.gz"
    with gzip.open(output, "wb", compresslevel=6) as file:
        file.write(data)
    log.info(
        "walk graph: %d nodes, %d edges, %.1f MB raw -> %s (%.1f MB)",
        len(graph.nodes),
        len(graph.edges),
        len(data) / 1e6,
        output.name,
        output.stat().st_size / 1e6,
    )
    return output
