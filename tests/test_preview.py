from shapely.geometry import LineString, Point, box

from rmsp import preview
from rmsp.config import settings


def test_extent_is_a_ground_square_around_the_bbox():
    frame = preview.extent()
    west, south, east, north = settings.bbox
    assert frame.west < west and frame.east > east
    assert frame.south < south and frame.north > north
    width_m = (frame.east - frame.west) * settings.m_per_deg_lng
    height_m = (frame.north - frame.south) * settings.m_per_deg_lat
    assert abs(width_m - height_m) < 1


def test_sea_lies_right_of_the_coastline():
    frame = box(0, 0, 10, 10)
    coastline = LineString([(0, 5), (10, 5)])
    sea = preview.sea_polygons([coastline], frame)
    assert len(sea) == 1
    assert sea[0].contains(Point(5, 2))
    assert not sea[0].contains(Point(5, 8))


def test_no_coastline_means_no_sea():
    assert preview.sea_polygons([], box(0, 0, 1, 1)) == []
