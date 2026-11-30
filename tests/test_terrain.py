from rmsp.config import settings
from rmsp.terrain import covering_tiles


def test_covering_tiles_span_the_game_terrain_zooms():
    tiles = covering_tiles()
    zooms = {tile.z for tile in tiles}
    assert zooms == set(range(settings.terrain_minzoom, settings.terrain_maxzoom + 1))
    assert min(zooms) == 6 and max(zooms) == 13
