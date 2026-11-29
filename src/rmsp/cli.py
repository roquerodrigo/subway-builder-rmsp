"""`rmsp` — one entry point for the whole pipeline."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

import typer

from rmsp import demand, generate, publish, routing, sources, specials, validate, walk_graph
from rmsp.config import settings

app = typer.Typer(
    add_completion=False,
    help="Generate the RMSP city for Subway Builder.",
)

_state = {"verbose": False}


@app.callback()
def _main(verbose: bool = typer.Option(False, "--verbose", "-v", help="debug logging")) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format="%(message)s")
    _state["verbose"] = verbose


@app.command(name="sources")
def cmd_sources() -> None:
    """Download the Geofabrik PBF and clip it to the city bbox (basemap + routing source)."""
    sources.acquire()


@app.command(name="generate")
def cmd_generate() -> None:
    """Generate the non-demand files via depot (roads, buildings index, airports,
    ocean_depth, PMTiles) into data/build + data/tiles."""
    generate.generate_base(verbose=_state["verbose"])


@app.command(name="walkgraph")
def cmd_walk_graph() -> None:
    """Build the pedestrian walk graph (walk_graph.bin.gz) from the clipped OSM PBF."""
    walk_graph.generate()


@app.command(name="demand")
def cmd_demand() -> None:
    """Download the pre-built demand (subway-builder-rmsp-demand-data release) into data/build/."""
    demand.fetch()


@app.command(name="specials")
def cmd_specials() -> None:
    """Inject the special demand POIs into data/build/demand_data.json: the airports by
    default (RMSP_AIRPORT_DEMAND), every POI with RMSP_SPECIAL_DEMAND=1.

    Run after the base demand is in data/build and before `routes` so the new pops get routed."""
    pois = specials.configured_pois()
    if pois:
        specials.add_specials(pois)


@app.command()
def routes() -> None:
    """Build the OSRM graph, route each commute on the road network, drop the short trips
    (RMSP_MIN_DRIVING_DISTANCE_M) and lay down the final straight-line trip geometry."""
    routing.routes()


@app.command(name="validate")
def cmd_validate() -> None:
    """Check the generated data files against the game's schema."""
    if not validate.validate():
        raise typer.Exit(1)


@app.command()
def bundle(
    version: str = typer.Option(..., help="release version, e.g. 6.0.0"),
) -> None:
    """Package dist/<CODE>-<version>.zip, laid out like the game's data folder."""
    publish.bundle(version)


@app.command()
def install(
    version: str = typer.Option("0.0.0-dev", help="version written into the mod manifest"),
    game_data_dir: Path = typer.Option(None, help="game data folder (default: RMSP_GAME_DATA_DIR)"),
) -> None:
    """Copy the mod and the data files into the game's data folder."""
    publish.install(version, game_data_dir)


@app.command(name="all")
def cmd_all() -> None:
    """Full pipeline: sources, generate, walkgraph, demand, specials, routes, validate.

    Demand is downloaded from the demand-data release, the airports are added to it
    (RMSP_AIRPORT_DEMAND; every POI with RMSP_SPECIAL_DEMAND), and `routes` drops the short
    commutes. Produces the validated data in data/build + data/tiles; `rmsp install` copies
    it into the game and `rmsp bundle` packages the release ZIP."""
    sources.acquire()
    generate.generate_base(verbose=_state["verbose"])
    walk_graph.generate()
    demand.fetch()
    pois = specials.configured_pois()
    if pois:
        specials.add_specials(pois)
    routing.routes()
    if not validate.validate():
        raise typer.Exit(1)


def _stop_game(executable: Path) -> None:
    subprocess.run(["pkill", "-9", "-f", str(executable)], check=False)
    for _ in range(25):
        if subprocess.run(["pgrep", "-f", str(executable)], capture_output=True).returncode:
            return
        time.sleep(0.2)


@app.command()
def debug(
    app_path: str = typer.Option(
        "/Applications/Subway Builder.app", "--app", help="Subway Builder .app bundle"
    ),
) -> None:
    """Relaunch the game for debugging: DevTools (DEBUG_PROD), a Chrome DevTools Protocol
    port (RMSP_DEBUG_PORT) and the game's agent-control server (--control), with the
    console captured to logs/. Running instances are killed, not quit: a graceful quit
    opens a save dialog nobody answers and leaves a second instance behind."""
    executable = Path(app_path) / "Contents" / "MacOS" / Path(app_path).stem
    if not executable.exists():
        typer.echo(f"game binary not found: {executable} (pass --app)")
        raise typer.Exit(1)
    _stop_game(executable)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = settings.logs_dir / f"debug-{datetime.now():%Y%m%d-%H%M%S}.log"
    log_file = open(log_path, "w")  # noqa: SIM115 — inherited by the game, which keeps writing
    subprocess.Popen(
        [str(executable), f"--remote-debugging-port={settings.debug_port}", "--control"],
        env={**os.environ, "DEBUG_PROD": "true", "SB_CONTROL": "1"},
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    typer.echo(f"debug: CDP on :{settings.debug_port}, agent control on -> log {log_path}")
