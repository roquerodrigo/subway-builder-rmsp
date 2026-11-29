from shapely.geometry import box

from rmsp.coastline import water_features


def test_water_features_merge_touching_water_and_drop_slivers():
    features = water_features(
        [box(0, 0, 0.1, 0.1), box(0.1, 0, 0.2, 0.1), box(1, 1, 1.0001, 1.0001)]
    )
    assert len(features) == 1
    feature = features[0]
    assert feature["properties"]["type"] == "water"
    assert feature["geometry"]["type"] == "MultiPolygon"
    assert feature["properties"]["area"] > 200_000
