import zlib

import mapbox_vector_tile
import mercantile
import pytest

from rmsp.tile_layers import (
    AirportLabel,
    is_labelled_airport,
    label_points,
    square_metres_per_unit,
    with_game_layers,
)

SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [1000, 0], [1000, 1000], [0, 1000], [0, 0]]]}


def _tile(features):
    layer = {"name": "landuse", "features": features, "extent": 4096}
    return zlib.compress(mapbox_vector_tile.encode([layer]))


def test_parks_and_aerodromes_are_copied_into_the_game_layers():
    tile = _tile(
        [
            {"geometry": SQUARE, "properties": {"kind": "park", "sort_rank": 189}},
            {"geometry": SQUARE, "properties": {"kind": "aerodrome", "sort_rank": 189}},
            {"geometry": SQUARE, "properties": {"kind": "residential"}},
        ]
    )
    decoded = mapbox_vector_tile.decode(zlib.decompress(with_game_layers(tile, 14, 6070, 9290, [])))
    assert len(decoded["landuse"]["features"]) == 3
    park = decoded["parks"]["features"][0]["properties"]
    assert park["area"] == round(1000 * 1000 * square_metres_per_unit(14, 9290))
    assert decoded["airports"]["features"][0]["properties"] == {"aeroway": "aerodrome"}


def test_tiles_without_parks_or_airports_are_left_alone():
    tile = _tile([{"geometry": SQUARE, "properties": {"kind": "residential"}}])
    assert with_game_layers(tile, 14, 6070, 9290, []) is None


def test_label_lands_in_the_tile_that_contains_it():
    label = AirportLabel("Guarulhos", -46.4731, -23.4356)
    tile = mercantile.tile(label.longitude, label.latitude, 12)
    points = label_points([label], 12, tile.x, tile.y)
    assert len(points) == 1
    assert points[0]["properties"] == {"aeroway": "aerodrome", "name": "Guarulhos"}
    column, row = points[0]["geometry"]["coordinates"]
    assert 0 <= column <= 4096 and 0 <= row <= 4096
    assert label_points([label], 12, tile.x + 1, tile.y) == []
    assert label_points([label], 5, *mercantile.tile(label.longitude, label.latitude, 5)[:2]) == []


def test_label_survives_the_tile_round_trip():
    label = AirportLabel("Congonhas", -46.6556, -23.6266)
    tile = mercantile.tile(label.longitude, label.latitude, 13)
    result = with_game_layers(_tile([]), 13, tile.x, tile.y, [label])
    airports = mapbox_vector_tile.decode(zlib.decompress(result))["airports"]["features"]
    assert airports[0]["properties"]["name"] == "Congonhas"


def test_unit_area_shrinks_with_zoom():
    assert square_metres_per_unit(13, 4645) == pytest.approx(
        4 * square_metres_per_unit(14, 9290), rel=1e-3
    )


def test_only_coded_aerodromes_get_labels():
    assert is_labelled_airport({"aeroway": "aerodrome", "name": "Congonhas", "iata": "CGH"})
    assert not is_labelled_airport(
        {"aeroway": "aerodrome", "name": "Fazenda Irohy", "icao": "SDIH"}
    )
    assert not is_labelled_airport({"aeroway": "helipad", "name": "Heliponto", "iata": "XXX"})
