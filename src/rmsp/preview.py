"""The city preview shown on the new-game screen (``preview.webp``).

Official cities get a square dark map of the region with the playable area outlined; a
modded city shows "no preview" unless it registers a ``mapImageUrl``. This draws the same
kind of picture from OSM — sea, water, main roads, town names and the metropolitan region
outline — over a square around the bbox, and the mod embeds it as a data URL.
"""

from __future__ import annotations

import io
import json
import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.patheffects as path_effects  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.collections import LineCollection, PatchCollection  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MatplotlibPath  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, shape  # noqa: E402
from shapely.geometry.base import BaseGeometry  # noqa: E402
from shapely.ops import polygonize, unary_union  # noqa: E402

from rmsp import external  # noqa: E402
from rmsp.config import settings  # noqa: E402

log = logging.getLogger(__name__)

LAND_COLOR = "#2b2b2b"
SEA_COLOR = "#1e1e1e"
WATER_COLOR = "#232323"
REGION_FILL = (1.0, 1.0, 1.0, 0.10)
REGION_OUTLINE = "#9be6d2"
LABEL_COLOR = "#a3a3a3"
LABEL_HALO = "#262626"
ROAD_STYLES = {
    "motorway": ("#5a5a5a", 1.3),
    "trunk": ("#555555", 1.1),
    "primary": ("#4a4a4a", 0.8),
    "secondary": ("#3f3f3f", 0.55),
}
WATER_FILTERS = ("wr/natural=water", "wr/waterway=riverbank", "wr/landuse=reservoir")
PLACE_FILTER = "n/place=city,town"
SEA_PROBE_OFFSET_DEGREES = 1e-5


@dataclass(frozen=True)
class Extent:
    west: float
    south: float
    east: float
    north: float

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return self.west, self.south, self.east, self.north


def extent() -> Extent:
    """A square on the ground around the bbox, with the configured margin."""
    west, south, east, north = settings.bbox
    centre_lng, centre_lat = (west + east) / 2, (south + north) / 2
    width_m = (east - west) * settings.m_per_deg_lng
    height_m = (north - south) * settings.m_per_deg_lat
    half_side_m = max(width_m, height_m) * settings.preview_margin / 2
    half_lng = half_side_m / settings.m_per_deg_lng
    half_lat = half_side_m / settings.m_per_deg_lat
    return Extent(
        centre_lng - half_lng, centre_lat - half_lat, centre_lng + half_lng, centre_lat + half_lat
    )


def sea_polygons(coastlines: Iterable[LineString], frame: Polygon) -> list[Polygon]:
    """The faces of ``frame`` cut by the coastlines that lie on their sea side.

    OSM coastlines keep the land on their left, so a face is sea when it holds more probe
    points from the right of the coastline segments than from their left.
    """
    lines = [line for line in coastlines if line.intersects(frame)]
    if not lines:
        return []
    clipped = unary_union(lines).intersection(frame)
    faces = list(polygonize(unary_union([clipped, frame.exterior])))
    right_probes: list[Point] = []
    left_probes: list[Point] = []
    for line in lines:
        coordinates = list(line.coords)
        for (x1, y1), (x2, y2) in zip(coordinates, coordinates[1:], strict=False):
            length = math.hypot(x2 - x1, y2 - y1)
            if length == 0:
                continue
            middle_x, middle_y = (x1 + x2) / 2, (y1 + y2) / 2
            normal_x = (y2 - y1) / length * SEA_PROBE_OFFSET_DEGREES
            normal_y = -(x2 - x1) / length * SEA_PROBE_OFFSET_DEGREES
            right_probes.append(Point(middle_x + normal_x, middle_y + normal_y))
            left_probes.append(Point(middle_x - normal_x, middle_y - normal_y))
    sea = []
    for face in faces:
        prepared = face.buffer(0)
        right = sum(1 for probe in right_probes if prepared.contains(probe))
        left = sum(1 for probe in left_probes if prepared.contains(probe))
        if right > left:
            sea.append(face)
    return sea


def _exported(source: Path, filters: Iterable[str], name: str, geometry_types: str) -> Path:
    filtered = settings.sources_dir / f"preview_{name}.osm.pbf"
    exported = settings.sources_dir / f"preview_{name}.geojsonseq"
    external.run(["osmium", "tags-filter", source, *filters, "-o", filtered, "--overwrite"])
    external.run(
        [
            "osmium",
            "export",
            filtered,
            "-f",
            "geojsonseq",
            f"--geometry-types={geometry_types}",
            "-o",
            exported,
            "--overwrite",
        ]
    )
    return exported


def _features(path: Path) -> list[dict]:
    features = []
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            line = line.strip("\x1e \n")
            if line:
                features.append(json.loads(line))
    return features


def _geometry(feature: dict) -> BaseGeometry | None:
    try:
        geometry = shape(feature["geometry"])
    except Exception:
        return None
    return geometry.buffer(0) if "Polygon" in geometry.geom_type else geometry


def _polygon_parts(geometry: BaseGeometry) -> list[Polygon]:
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, MultiPolygon):
        return list(geometry.geoms)
    return [part for part in getattr(geometry, "geoms", []) if isinstance(part, Polygon)]


def _polygon_path(polygon: Polygon) -> MatplotlibPath:
    rings = [polygon.exterior, *polygon.interiors]
    vertices: list[tuple[float, float]] = []
    codes: list = []
    for ring in rings:
        coordinates = list(ring.coords)
        vertices.extend(coordinates)
        codes.extend(
            [MatplotlibPath.MOVETO]
            + [MatplotlibPath.LINETO] * (len(coordinates) - 2)
            + [MatplotlibPath.CLOSEPOLY]
        )
    return MatplotlibPath(vertices, codes)


def _fill(axes: Axes, geometries: Iterable[BaseGeometry], **style) -> None:
    patches = [
        PathPatch(_polygon_path(part))
        for geometry in geometries
        for part in _polygon_parts(geometry)
        if not part.is_empty
    ]
    if patches:
        axes.add_collection(PatchCollection(patches, **style))


def _draw_roads(axes: Axes, roads: list[dict]) -> None:
    for highway, (color, width) in reversed(ROAD_STYLES.items()):
        segments = []
        for feature in roads:
            if feature["properties"].get("highway", "").removesuffix("_link") != highway:
                continue
            geometry = feature["geometry"]
            lines = [geometry["coordinates"]] if geometry["type"] == "LineString" else []
            segments.extend(lines)
        if segments:
            axes.add_collection(
                LineCollection(segments, colors=color, linewidths=width, capstyle="round")
            )


def _draw_labels(axes: Axes, places: list[dict], frame: Extent) -> None:
    def population(feature: dict) -> int:
        try:
            return int(str(feature["properties"].get("population", "0")).replace(".", ""))
        except ValueError:
            return 0

    renderer = axes.figure.canvas.get_renderer()  # type: ignore[attr-defined]
    placed: list = []
    for feature in sorted(places, key=lambda feature: -population(feature)):
        name = feature["properties"].get("name")
        lng, lat = feature["geometry"]["coordinates"]
        if not name or not (frame.west < lng < frame.east and frame.south < lat < frame.north):
            continue
        is_city = feature["properties"].get("place") == "city"
        text = axes.text(
            lng,
            lat,
            name,
            color=LABEL_COLOR,
            fontsize=settings.preview_size_px / 1024 * (6.5 if is_city else 5.2),
            fontweight="bold" if is_city else "normal",
            ha="center",
            va="center",
            path_effects=[path_effects.withStroke(linewidth=1.6, foreground=LABEL_HALO)],
        )
        extent_box = text.get_window_extent(renderer=renderer).expanded(1.15, 1.3)
        if any(extent_box.overlaps(other) for other in placed):
            text.remove()
            continue
        placed.append(extent_box)


def render(
    frame: Extent,
    sea: list[Polygon],
    water: list[BaseGeometry],
    roads: list[dict],
    places: list[dict],
    region: BaseGeometry,
) -> bytes:
    """The preview as WebP bytes."""
    size_inches = settings.preview_size_px / 100
    figure = plt.figure(figsize=(size_inches, size_inches), dpi=100)
    axes = figure.add_axes((0, 0, 1, 1))
    axes.set_xlim(frame.west, frame.east)
    axes.set_ylim(frame.south, frame.north)
    axes.set_aspect(settings.m_per_deg_lat / settings.m_per_deg_lng)
    axes.set_axis_off()
    figure.patch.set_facecolor(LAND_COLOR)
    _fill(axes, sea, facecolor=SEA_COLOR, edgecolor="none")
    _fill(axes, water, facecolor=WATER_COLOR, edgecolor="none")
    _draw_roads(axes, roads)
    _fill(axes, [region], facecolor=REGION_FILL, edgecolor="none")
    _fill(axes, [region], facecolor="none", edgecolor=REGION_OUTLINE, linewidth=1.6)
    figure.canvas.draw()
    _draw_labels(axes, places, frame)
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", facecolor=LAND_COLOR)
    plt.close(figure)
    output = io.BytesIO()
    Image.open(buffer).convert("RGB").save(output, format="WEBP", quality=settings.preview_quality)
    return output.getvalue()


def _region(boundary_path: Path, frame: Extent) -> BaseGeometry:
    for feature in _features(boundary_path):
        if feature["properties"].get("name") == settings.preview_region_name:
            geometry = _geometry(feature)
            if geometry is not None and not geometry.is_empty:
                return geometry
    log.warning("region %r not in OSM — outlining the bbox", settings.preview_region_name)
    return box(*settings.bbox)


def generate() -> Path:
    """Write ``data/build/preview.webp`` from the regional PBF."""
    settings.ensure_dirs()
    frame = extent()
    clipped = settings.sources_dir / "preview.osm.pbf"
    external.run(
        [
            "osmium",
            "extract",
            "--bbox",
            ",".join(str(value) for value in frame.bounds),
            "--strategy=smart",
            settings.pbf,
            "-o",
            clipped,
            "--overwrite",
        ]
    )
    road_filter = "w/highway=" + ",".join(f"{highway},{highway}_link" for highway in ROAD_STYLES)
    roads = _features(_exported(clipped, [road_filter], "roads", "linestring"))
    water_features = _features(_exported(clipped, WATER_FILTERS, "water", "polygon"))
    coastline_features = _features(
        _exported(clipped, ["w/natural=coastline"], "coastline", "linestring")
    )
    places = _features(_exported(clipped, [PLACE_FILTER], "places", "point"))
    boundary = _exported(clipped, [f"r/name={settings.preview_region_name}"], "region", "polygon")
    frame_polygon = box(*frame.bounds)
    coastlines = [shape(feature["geometry"]) for feature in coastline_features]
    sea = sea_polygons(coastlines, frame_polygon)
    water = [geometry for feature in water_features if (geometry := _geometry(feature))]
    image = render(frame, sea, water, roads, places, _region(boundary, frame))
    output = settings.build_dir / "preview.webp"
    output.write_bytes(image)
    log.info(
        "preview: %d roads, %d water bodies, %d sea faces, %d places -> %s (%.0f KB)",
        len(roads),
        len(water),
        len(sea),
        len(places),
        output,
        len(image) / 1000,
    )
    return output
