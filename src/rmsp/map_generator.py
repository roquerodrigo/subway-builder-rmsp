"""depot's map generator adjusted to the tile layers game 1.8 reads.

Defined at module level because depot hands the generator to worker processes.
"""

from __future__ import annotations

from pathlib import Path

from depot.maps import MapGen

from rmsp import tile_layers
from rmsp.config import settings


class GameMapGenerator(MapGen):
    """The building tiles keep the per-building ``id``, and the ``parks``/``airports``
    layers are added to depot's base tiles right before the buildings are merged in."""

    def _run_command(self, cmd, cwd=None):
        if isinstance(cmd, list) and cmd[:1] == ["tippecanoe"] and "--layer=buildings" in cmd:
            cmd = [*cmd, "--include=id"]
        if isinstance(cmd, list) and cmd[:1] == ["tile-join"]:
            base_tiles = [arg for arg in cmd if str(arg).endswith("-fixed.mbtiles")]
            if base_tiles:
                labels = tile_layers.airport_labels(settings.pbf_clip, settings.sources_dir)
                tile_layers.add_game_layers(Path(base_tiles[0]), labels)
        return super()._run_command(cmd, cwd=cwd)
