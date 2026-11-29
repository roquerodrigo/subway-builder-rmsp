import struct

import pytest

from rmsp.walk_graph import WalkableWays, WalkGraphBinary, WalkGraphBuilder, segment_length_m


def _cross_graph(minimum_component_nodes=1):
    builder = WalkGraphBuilder(minimum_component_nodes)
    builder.add_line([[0.0, 0.0], [0.001, 0.0], [0.002, 0.0]])
    builder.add_line([[0.001, -0.001], [0.001, 0.0], [0.001, 0.001]])
    return builder.build()


def test_lines_split_at_shared_vertices():
    graph = _cross_graph()
    assert len(graph.nodes) == 5
    assert len(graph.edges) == 4
    assert all(not edge.interior for edge in graph.edges)


def test_interior_vertices_become_edge_geometry():
    builder = WalkGraphBuilder()
    builder.add_line([[0.0, 0.0], [0.0005, 0.0001], [0.001, 0.0]])
    graph = builder.build()
    assert len(graph.nodes) == 2
    assert graph.edges[0].interior == [(5000, 1000)]


def test_edge_length_is_metres_along_the_line():
    graph = _cross_graph()
    assert graph.edges[0].length_m == pytest.approx(111.2, abs=0.5)
    assert segment_length_m((0, 0), (0, 10_000)) == pytest.approx(111.2, abs=0.5)


def test_small_components_are_dropped():
    builder = WalkGraphBuilder(minimum_component_nodes=3)
    builder.add_line([[0.0, 0.0], [0.001, 0.0], [0.002, 0.0]])
    builder.add_line([[0.0, 0.0], [0.0, 0.001]])
    builder.add_line([[1.0, 1.0], [1.001, 1.0]])
    graph = builder.build()
    assert len(graph.nodes) == 3
    assert all(edge.start < 3 and edge.end < 3 for edge in graph.edges)


def test_binary_layout_matches_the_game_reader():
    graph = _cross_graph()
    data = WalkGraphBinary.encode(graph)
    header = WalkGraphBinary.read_header(data)
    assert header.version == 1
    assert (header.node_count, header.edge_count) == (5, 4)
    assert WalkGraphBinary.expected_size(header) == len(data)
    assert header.bbox == (0.0, -0.001, 0.002, 0.001)
    first_edge = struct.unpack_from("<6I", data, 56 + 5 * 8)
    assert first_edge[-1] == 2 * header.edge_count
    center = graph.nodes.index((10_000, 0))
    assert first_edge[center + 1] - first_edge[center] == 4


def test_walkable_tags():
    assert WalkableWays.is_walkable({"highway": "residential"})
    assert not WalkableWays.is_walkable({"highway": "motorway"})
    assert not WalkableWays.is_walkable({"highway": "footway", "footway": "sidewalk"})
    assert not WalkableWays.is_walkable({"highway": "service", "access": "private"})
    assert WalkableWays.is_walkable({"highway": "service", "access": "private", "foot": "yes"})
    assert not WalkableWays.is_walkable({"highway": "cycleway"})
    assert WalkableWays.is_walkable({"highway": "cycleway", "foot": "designated"})
