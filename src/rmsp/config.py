"""Single source of truth for the RMSP build: city params, tuning knobs, paths.

Every scalar knob (str/int/float/bool) can be overridden from the environment or a
``.env`` file at the project root — the env var name is shown next to each field. A real
shell ``export`` wins over ``.env`` (``load_dotenv`` does not clobber vars already set).
Copy ``.env.example`` to ``.env`` to change the build without touching code. Non-scalar
knobs (dicts/tuples/sets) stay as code constants.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

_FALSEY = {"0", "false", "no", ""}


def _env(name: str, default, cast):
    """A dataclass field defaulting to ``cast(os.environ[name])``, else *default*.

    Casting is deferred to instantiation via ``default_factory`` so ``.env`` (loaded
    above) is already in ``os.environ`` by the time it runs.
    """

    def factory(n=name, d=default, c=cast):
        raw = os.environ.get(n)
        return d if raw is None or raw == "" else c(raw)

    return field(default_factory=factory)


def _as_bool(raw: str) -> bool:
    return raw.strip().lower() not in _FALSEY


def env_str(name: str, default: str):
    return _env(name, default, str)


def env_int(name: str, default: int):
    return _env(name, default, int)


def env_float(name: str, default: float):
    return _env(name, default, float)


def env_bool(name: str, default: bool):
    return _env(name, default, _as_bool)


@dataclass(frozen=True)
class Settings:
    code: str = env_str("RMSP_CODE", "RMSP")
    name: str = env_str("RMSP_NAME", "São Paulo")
    description: str = env_str(
        "RMSP_DESCRIPTION",
        "Região Metropolitana de São Paulo com demanda real da "
        "Pesquisa Origem-Destino do Metrô-SP.",
    )
    country: str = env_str("RMSP_COUNTRY", "BR")
    country_label: str = env_str("RMSP_COUNTRY_LABEL", "Brazil")
    country_emoji: str = env_str("RMSP_COUNTRY_EMOJI", "🇧🇷")
    # One of the game's CITY_DIFFICULTIES: very-easy, easy, medium, hard, very-hard.
    difficulty: str = env_str("RMSP_DIFFICULTY", "hard")
    # 0 = the simulated Σ pop.size after short commutes are dropped, which drives the
    # simulation cost.
    population: int = env_int("RMSP_POPULATION", 0)
    center_lat: float = env_float("RMSP_CENTER_LAT", -23.625)
    center_lng: float = env_float("RMSP_CENTER_LNG", -46.45)
    zoom: float = env_float("RMSP_ZOOM", 9.78)
    # The bbox fills a full HD (1920x1080) window at this zoom, so zooming out never shows
    # the empty area around the map.
    min_zoom: float = env_float("RMSP_MIN_ZOOM", 9.78)
    # Cobre todo o extent da Pesquisa OD 2023 (527 zonas) + ~1 km de margem: Embu (O) a Mogi
    # (L), Franco da Rocha (N) à borda da Billings (S). (min_lng, min_lat, max_lng, max_lat)
    bbox: tuple[float, float, float, float] = (-47.22, -24.08, -45.68, -23.17)
    # Worker processes for the buildings-index build pass. 0 = auto (all but one core).
    build_workers: int = env_int("RMSP_BUILD_WORKERS", 0)

    # Drop buildings below this footprint (m²); depot uses it as building_index_filter_size.
    # At ~120 m² the whole-RMSP index stays under the renderer's ~2 GB JSON heap.
    bldg_area_min_m2: float = env_float("RMSP_BLDG_AREA_MIN_M2", 120.0)
    # deg->m scale at ~lat -23.5, used by the straight-line routing metric (routing.py).
    m_per_deg_lat: float = env_float("RMSP_M_PER_DEG_LAT", 110900.0)
    m_per_deg_lng: float = env_float("RMSP_M_PER_DEG_LNG", 101900.0)
    # generate.py pre-drops buildings below this footprint (m²) before mapshaper (Overture's
    # ~7M tiny features OOM its -clean). A touch under bldg_area_min_m2 so mapshaper's own
    # filter still makes the final cut identically.
    bldg_prefilter_m2: float = env_float("RMSP_BLDG_PREFILTER_M2", 100.0)

    # depot MapGen inputs (non-demand: roads, buildings, airports, ocean, pmtiles)
    maxzoom: int = env_int("RMSP_MAXZOOM", 15)
    building_index_simplification: float = env_float("RMSP_BUILDING_SIMPLIFY_M", 1.0)
    create_building_foundations: bool = env_bool("RMSP_BUILDING_FOUNDATIONS", True)
    create_ocean_foundations: bool = env_bool("RMSP_OCEAN_FOUNDATIONS", True)
    # V8 heap (GB) for mapshaper's -clean on the ~1 GB pre-filtered buildings; depot's 4 OOMs.
    mapshaper_ram_gb: float = env_float("RMSP_MAPSHAPER_RAM_GB", 10.0)
    # Cap (KB) per building tile in the pmtiles; tippecanoe drops the smallest to stay under
    # it. depot 1.2.0+ defaults to no cap (None) — we keep the historical 450 KB. 0 disables.
    max_building_tile_kb: int = env_int("RMSP_MAX_BUILDING_TILE_KB", 450)
    label_cities: list[str] = field(default_factory=lambda: ["city", "town", "borough"])
    label_suburbs: list[str] = field(default_factory=lambda: ["suburb", "village"])
    label_neighborhoods: list[str] = field(
        default_factory=lambda: ["neighbourhood", "quarter", "hamlet", "locality"]
    )

    demand_release_url: str = env_str(
        "RMSP_DEMAND_URL",
        "https://github.com/roquerodrigo/subway-builder-rmsp-demand-data/releases/download/"
        "v4.0.0-rc.1/demand_data_rmsp_100pct_2026-08-08_1609.zip",
    )
    # Inject depot code-prefixed POIs (rmsp.specials.POIS) into demand_data.json before routing.
    # Off by default: the demand-data release already carries named OSM destinations, so the
    # curated POIs are opt-in (RMSP_SPECIAL_DEMAND=1).
    special_demand: bool = env_bool("RMSP_SPECIAL_DEMAND", False)
    # The published demand has no airport points; game 1.8 times AIR_ trips on their own
    # curve, so the airport POIs are injected even when the other special demand is off.
    airport_demand: bool = env_bool("RMSP_AIRPORT_DEMAND", True)

    walk_graph_highways: frozenset[str] = frozenset(
        {
            "footway",
            "path",
            "pedestrian",
            "steps",
            "living_street",
            "residential",
            "service",
            "unclassified",
            "tertiary",
            "tertiary_link",
            "secondary",
            "secondary_link",
            "primary",
            "primary_link",
            "trunk",
            "trunk_link",
            "track",
            "corridor",
        }
    )
    walk_graph_foot_only_highways: frozenset[str] = frozenset({"cycleway", "bridleway"})
    walk_graph_skipped_footways: frozenset[str] = frozenset({"sidewalk", "crossing"})
    walk_graph_minimum_component_nodes: int = env_int("RMSP_WALK_GRAPH_MIN_COMPONENT_NODES", 100)

    # Terrarium elevation tiles; the game drapes the map over them when 3D terrain is on.
    terrain_tiles_url: str = env_str(
        "RMSP_TERRAIN_TILES_URL",
        "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    )
    terrain_minzoom: int = 6
    terrain_maxzoom: int = 13

    # Water bodies drawn behind the schematic network diagram.
    coastline_minimum_area_m2: float = env_float("RMSP_COASTLINE_MIN_AREA_M2", 200_000.0)
    coastline_simplify_degrees: float = env_float("RMSP_COASTLINE_SIMPLIFY_DEG", 0.0003)

    # Square city preview on the new-game screen: side in pixels, ground margin around
    # the bbox, WebP quality, and the OSM relation outlined as the playable region.
    preview_size_px: int = env_int("RMSP_PREVIEW_SIZE_PX", 1024)
    preview_margin: float = env_float("RMSP_PREVIEW_MARGIN", 1.15)
    preview_quality: int = env_int("RMSP_PREVIEW_QUALITY", 80)
    preview_region_name: str = env_str("RMSP_PREVIEW_REGION", "Região Metropolitana de São Paulo")

    # OSM keys copied into building_tags; a building is kept when it has any of the
    # describing keys.
    building_tag_keys: frozenset[str] = frozenset(
        {
            "building",
            "name",
            "amenity",
            "shop",
            "office",
            "tourism",
            "leisure",
            "healthcare",
            "religion",
            "sport",
            "man_made",
            "brand",
            "operator",
            "website",
            "wikidata",
            "addr:street",
            "addr:housenumber",
            "addr:postcode",
            "addr:city",
        }
    )
    building_describing_keys: frozenset[str] = frozenset(
        {
            "name",
            "amenity",
            "shop",
            "office",
            "tourism",
            "leisure",
            "healthcare",
            "man_made",
            "brand",
            "addr:street",
        }
    )

    # 5000 is taken by macOS Control Center (AirPlay). OSRM calls are localhost-bound, so
    # over-subscribe the workers.
    osrm_port: int = env_int("RMSP_OSRM_PORT", 5050)
    debug_port: int = env_int("RMSP_DEBUG_PORT", 9222)
    route_workers: int = env_int("RMSP_ROUTE_WORKERS", 16)
    # Drop commutes whose routed car distance is under this many metres — short, local trips
    # the metro can't realistically win. 0 disables the filter. The point index (popIds,
    # residents, jobs) is rebuilt afterwards and demand-less points are dropped.
    min_driving_distance_m: float = env_float("RMSP_MIN_DRIVING_DISTANCE_M", 1000.0)
    # Skip OSRM and use the straight-line distance between each pop's two points (distance from the
    # equirectangular metric, seconds from route_straight_speed_kmh). Near-instant.
    route_straight_line: bool = env_bool("RMSP_ROUTE_STRAIGHT_LINE", False)
    route_straight_speed_kmh: float = env_float("RMSP_ROUTE_STRAIGHT_SPEED_KMH", 30.0)

    geofabrik_pbf_url: str = env_str(
        "RMSP_GEOFABRIK_PBF_URL",
        "https://download.geofabrik.de/south-america/brazil/sudeste-latest.osm.pbf",
    )

    def n_build_workers(self) -> int:
        """Resolve :attr:`build_workers` (0 = all but one core, floor 1)."""
        return self.build_workers if self.build_workers > 0 else max(1, (os.cpu_count() or 2) - 1)

    @property
    def data_dir(self) -> Path:
        return PROJECT_ROOT / "data"

    @property
    def sources_dir(self) -> Path:
        return self.data_dir / "sources"

    @property
    def build_dir(self) -> Path:
        return self.data_dir / "build"

    @property
    def tiles_dir(self) -> Path:
        return self.data_dir / "tiles"

    @property
    def dist_dir(self) -> Path:
        """Release artifacts (the map .zip) — at the project root."""
        return PROJECT_ROOT / "dist"

    @property
    def game_data_dir(self) -> Path:
        """The game's data folder (macOS default), where `rmsp install` copies the map."""
        configured = os.environ.get("RMSP_GAME_DATA_DIR")
        if configured:
            return Path(configured).expanduser()
        return Path.home() / "Library" / "Application Support" / "metro-maker4"

    @property
    def logs_dir(self) -> Path:
        """Timestamped game-console logs from `rmsp debug` (gitignored)."""
        return PROJECT_ROOT / "logs"

    @property
    def pbf(self) -> Path:
        return self.sources_dir / "sudeste-latest.osm.pbf"

    @property
    def pbf_clip(self) -> Path:
        return self.sources_dir / "rmsp.osm.pbf"

    def ensure_dirs(self) -> None:
        for d in (self.sources_dir, self.build_dir, self.tiles_dir):
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()
