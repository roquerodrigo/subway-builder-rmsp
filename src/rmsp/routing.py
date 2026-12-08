"""Real car trip times and distances for every commute, from a local OSRM server.

The game compares each commute against its car trip using ``drivingSeconds`` and
``drivingDistance``. Game 1.8 no longer reads a pop's ``drivingPath`` (it fetches routes
for its own cities only), so no geometry is written.
"""

from __future__ import annotations

import json
import logging
import math
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rmsp import demand_filter, external, geojson
from rmsp.config import settings

log = logging.getLogger(__name__)

OSRM_LOG = Path("/tmp/rmsp_osrm.log")


def _osrm_base() -> Path:
    return settings.sources_dir / "rmsp.osrm"


def _car_profile() -> Path:
    prefix = Path(external.capture(["brew", "--prefix", "osrm-backend"]))
    return prefix / "share" / "osrm-backend" / "profiles" / "car.lua"


def build_graph() -> None:
    """osrm-extract + partition + customize on the clipped PBF (MLD)."""
    base = _osrm_base()
    log.info("building OSRM graph")
    external.run(["osrm-extract", "-p", _car_profile(), settings.pbf_clip])
    external.run(["osrm-partition", base])
    external.run(["osrm-customize", base])


def _route_url(origin: list[float], destination: list[float]) -> str:
    return (
        f"http://127.0.0.1:{settings.osrm_port}/route/v1/driving/"
        f"{origin[0]},{origin[1]};{destination[0]},{destination[1]}?overview=false"
    )


def _wait_ready(timeout: float = 20.0) -> None:
    url = _route_url(
        [settings.center_lng, settings.center_lat],
        [settings.center_lng + 0.01, settings.center_lat + 0.01],
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=2).read()  # noqa: S310
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("OSRM server did not become ready")


def _load_demand() -> tuple[Path, dict]:
    path = settings.build_dir / "demand_data.json"
    return path, json.loads(path.read_text())


def _save_demand(path: Path, demand: dict) -> None:
    geojson.write_json(demand, path)
    geojson.write_json_gz(demand, settings.build_dir / "demand_data.json.gz")


def route_pops() -> None:
    """Set each pop's drivingSeconds/drivingDistance from its OSRM car route; a pop whose
    route fails keeps its previous values."""
    path, demand = _load_demand()
    locations = {point["id"]: point["location"] for point in demand["points"]}
    stats = {"ok": 0, "fail": 0, "skip": 0}

    def work(pop: dict) -> None:
        origin, destination = locations.get(pop["residenceId"]), locations.get(pop["jobId"])
        if not origin or not destination or origin == destination:
            stats["skip"] += 1
            return
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(_route_url(origin, destination), timeout=20) as r:  # noqa: S310
                    data = json.load(r)
                if data.get("code") == "Ok" and data.get("routes"):
                    route = data["routes"][0]
                    pop["drivingSeconds"] = round(route["duration"])
                    pop["drivingDistance"] = round(route["distance"])
                    stats["ok"] += 1
                    return
                break
            except Exception:
                if attempt == 2:
                    break
        stats["fail"] += 1

    with ThreadPoolExecutor(max_workers=settings.route_workers) as executor:
        list(executor.map(work, demand["pops"]))
    _save_demand(path, demand)
    log.info("routed ok=%d fail=%d skip=%d", stats["ok"], stats["fail"], stats["skip"])


def _straight_m(origin: list[float], destination: list[float]) -> float:
    dx = (destination[0] - origin[0]) * settings.m_per_deg_lng
    dy = (destination[1] - origin[1]) * settings.m_per_deg_lat
    return math.hypot(dx, dy)


def straight_line_pops() -> None:
    """Without OSRM: straight-line distance and a flat average speed."""
    path, demand = _load_demand()
    locations = {point["id"]: point["location"] for point in demand["points"]}
    metres_per_second = settings.route_straight_speed_kmh / 3.6
    routed = skipped = 0
    for pop in demand["pops"]:
        origin, destination = locations.get(pop["residenceId"]), locations.get(pop["jobId"])
        if not origin or not destination or origin == destination:
            skipped += 1
            continue
        distance = _straight_m(origin, destination)
        pop["drivingDistance"] = round(distance)
        pop["drivingSeconds"] = round(distance / metres_per_second) if metres_per_second else 0
        routed += 1
    _save_demand(path, demand)
    log.info(
        "straight-line routed ok=%d skip=%d (@ %.0f km/h)",
        routed,
        skipped,
        settings.route_straight_speed_kmh,
    )


def without_driving_paths(demand: dict) -> dict:
    for pop in demand["pops"]:
        pop.pop("drivingPath", None)
    return demand


def drop_driving_paths() -> None:
    path, demand = _load_demand()
    _save_demand(path, without_driving_paths(demand))
    log.info(
        "driving paths dropped -> demand_data.json.gz (%.2f MB)",
        geojson.mb(path.with_suffix(".json.gz")),
    )


def _prune_short_commutes() -> None:
    if settings.min_driving_distance_m > 0:
        demand_filter.drop_short_commutes(settings.min_driving_distance_m)


def routes() -> None:
    """Route every commute on OSRM (or by straight line with RMSP_ROUTE_STRAIGHT_LINE),
    drop the ones under min_driving_distance_m and strip any leftover drivingPath."""
    if settings.route_straight_line:
        log.info("straight-line routing (RMSP_ROUTE_STRAIGHT_LINE)")
        straight_line_pops()
    else:
        build_graph()
        process = external.popen(
            ["osrm-routed", "--algorithm", "mld", _osrm_base(), "-p", str(settings.osrm_port)],
            OSRM_LOG,
        )
        try:
            _wait_ready()
            route_pops()
        finally:
            process.terminate()
    _prune_short_commutes()
    drop_driving_paths()
