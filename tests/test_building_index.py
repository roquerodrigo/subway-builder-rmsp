import struct

import pytest

from rmsp.building_index import BuildingIndexBinary, match_features


def _square(x, y, size=0.001):
    ring = [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]
    return {"type": "Polygon", "coordinates": [ring]}


def _index(squares):
    count = len(squares)
    rings = count
    coords = 5 * count
    header = struct.pack(
        "<IBBHIIIIIIII", 0x49424253, 1, 0, 0, count, 1, 1, rings, coords, 1, count, 0
    )
    header += struct.pack("<6d", 0.0009, 1.0, 0.0, 0.0, 1.0, 1.0)
    body = bytearray(header)
    for x, y in squares:
        body += struct.pack("<4d", x, y, round(x + 0.001, 5), round(y + 0.001, 5))
    body += struct.pack(f"<{count}f", *([1.0] * count))
    body += bytes((-len(body)) % 8)
    body += struct.pack(f"<{count + 1}I", *range(count + 1))
    body += struct.pack(f"<{rings + 1}I", *range(0, coords + 1, 5))
    body += bytes((-len(body)) % 8)
    for x, y in squares:
        for point in _square(x, y)["coordinates"][0]:
            body += struct.pack("<2d", *point)
    body += struct.pack("<2I", 0, 1) + struct.pack("<I", 0) + struct.pack("<2I", 0, count)
    body += struct.pack(f"<{count}I", *range(count))
    return bytes(body)


def test_core_size_is_the_whole_depot_file():
    data = _index([(0.1, 0.1), (0.2, 0.2)])
    assert BuildingIndexBinary(data).core_size() == len(data)


def test_heights_and_ids_sections_follow_the_game_layout():
    index = BuildingIndexBinary(_index([(0.1, 0.1), (0.2, 0.2)]))
    data = index.with_heights_and_ids([12.0, 4.0], [7, 9])
    assert data[5] == 3
    assert struct.unpack_from("<I", data, 36)[0] == 2
    offset = (index.core_size() + 7) & ~7
    assert struct.unpack_from("<2f", data, offset) == (12.0, 4.0)
    offset = (offset + 8 + 7) & ~7
    assert struct.unpack_from("<3I", data, offset) == (0, 1, 2)
    offset = (offset + 12 + 7) & ~7
    assert struct.unpack_from("<2d", data, offset) == (7.0, 9.0)
    assert offset + 16 == len(data)


def test_features_depot_skipped_are_passed_over():
    index = BuildingIndexBinary(_index([(0.1, 0.1), (0.2, 0.2)]))
    features = [
        {"geometry": _square(0.1, 0.1), "properties": {"id": 1}},
        {"geometry": None, "properties": {"id": 2}},
        {"geometry": _square(0.5, 0.5), "properties": {"id": 3}},
        {"geometry": _square(0.2, 0.2), "properties": {"id": 4}},
    ]
    assert [f["properties"]["id"] for f in match_features(index, features)] == [1, 4]


def test_unmatched_buildings_fail_loudly():
    index = BuildingIndexBinary(_index([(0.1, 0.1)]))
    with pytest.raises(RuntimeError):
        match_features(index, [{"geometry": _square(0.3, 0.3), "properties": {"id": 1}}])
