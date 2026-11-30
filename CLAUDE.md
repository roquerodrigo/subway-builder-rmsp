# subway-builder-rmsp

Generator that builds a playable São Paulo metro area (RMSP) city for
[Subway Builder](https://www.subwaybuilder.com) **1.8+**, shipped as a minimal mod
that registers the city plus the data files the game reads from
`cities/data/RMSP/`. Non-demand files (roads, buildings index, airports, ocean
depth, PMTiles basemap) come from the official `depot` library, adjusted to the
layers game 1.8 reads; the walk graph is built here from OSM; the demand is
downloaded pre-built from the `subway-builder-rmsp-demand-data` release and only
routed here. Public repo: `roquerodrigo/subway-builder-rmsp`.

## Setup

`depot` shells out to many CLI tools (osmium, tippecanoe/tile-join, pmtiles,
osrm-*, ogr2ogr, jq, sqlite3, java, node, mapshaper, planetiler.jar) and its
`MapGen` constructor fails if any is missing — the full install list is in the
README's **Pré-requisitos** section. Then `uv sync`.

Knobs are env-overridable: copy `.env.example` to `.env` (a shell `export`
still wins over `.env`). Only scalar knobs are; bbox, tag sets and the
special-demand POIs live in code.

## Running

```bash
uv run rmsp all                 # sources -> generate -> walkgraph -> demand -> specials -> routes -> validate
uv run rmsp install             # copy the mod + data files into the game data folder
uv run rmsp bundle --version X.Y.Z
```

`specials` must run before `routes` so the injected pops get routed; by default
it injects only the airports (`RMSP_AIRPORT_DEMAND`), all curated POIs with
`RMSP_SPECIAL_DEMAND=1`. `rmsp debug` kills the running game and relaunches it
with DevTools, a CDP port (`RMSP_DEBUG_PORT`) and the agent-control server
(`--control`), logging the console to `logs/`.

## Test & lint

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

CI (`.github/workflows/ci.yml`) runs the shared `python-lint` and `python-test`
workflows from `roquerodrigo/workflows` on Python 3.12.

## Conventions and gotchas

- **`config.py` is the single source of truth.** Every magic number (bbox,
  simplification tolerances, ports, URLs, paths, walkable tag sets) lives in
  `Settings`, not scattered across modules.
- **What the game reads (1.8).** Only `buildings_index.bin` (no JSON index).
  Optional extras it picks up from `cities/data/<CODE>/`: `walk_graph.bin.gz`
  (SBWG v1; without it walks fall back to straight lines), `building_tags.json`
  (only exposed to mods through the buildings API), `ocean_depth_index.json`,
  `foundations.pmtiles`, `terrain_dem.pmtiles` (Terrarium 256 px PNG, z6–13,
  served as `map://<CODE>/terrain/...` when the player turns 3D terrain on; a
  missing tile renders flat) and `coastline.geojson` (`water` polygons drawn by
  the force-directed schematic; without it its water toggle switches off).
  Tiles must carry the layers
  the game style reads: `parks` (with `area`), `airports` (`aeroway`, and a
  named point per aerodrome for labels), `commercial` (`type=college` for
  colleges), `buildings` (`height`, `id`). The game serves a registered city's
  tiles itself (`map://<CODE>/tiles/...` from `tiles.pmtiles`), so the mod only
  calls `registerCity` (with `preview.webp` embedded as a `mapImageUrl` data URL;
  a modded city shows no new-game preview otherwise; the game adds the country filter
  chip by itself, so no `cities.registerTab`), plus a
  DOM patch that swaps `CountryFlag`'s two-letter placeholder for the country's SVG
  (the game's flag table is not exposed to mods and has no BR) — keep it that small.
- **depot is adjusted, not forked.** `map_generator.GameMapGenerator` subclasses
  `MapGen` and intercepts `_run_command`: it adds `--include=id` to the building
  tippecanoe call and adds the `parks`/`airports` layers to the `-fixed.mbtiles`
  right before the buildings merge. It must stay at module level (depot pickles
  the generator for worker processes). Recheck these hooks, `_prefilter_buildings`
  and the private `_fetch_overture_buildings`/`buildings_geojson` on any depot bump
  (pinned by git tag in `pyproject.toml`).
- **Building ids.** `_prefilter_buildings` numbers every kept building (`id`,
  replacing Overture's string id). `building_index.add_heights_and_ids` matches
  depot's indexed buildings back to the cleaned features by bounds and appends
  the heights + ids sections (flags 3) the game uses for `demolishedOsmIds`.
  Overture carries no OSM ids, so `building_tags` matches each described OSM
  building to the smallest indexed building containing its interior point.
- **Demand comes from another repo.** `RMSP_DEMAND_URL` pins a
  `subway-builder-rmsp-demand-data` release asset: one zip per sizing (5–100% of
  the observed trips; the default is the 100% package) whose
  `demand_data.json.gz` is kept, or a bare `demand_data.json.gz`. A schema
  change there breaks `validate.py`'s exact key checks.
- **OD demand invariant**: `points.residents`/`points.jobs` are the
  commute-matrix marginals (Σ `pop.size` by home / by workplace zone), **not**
  the zone's total population — the game requires
  `Σ residents == Σ jobs == Σ pop.size`. Each pop is listed in the `popIds` of
  **both** its origin and destination zones, otherwise the Workers tab shows
  no arrival/departure times. Anything that drops pops (e.g.
  `demand_filter.prune_short_commutes`) must rebuild `popIds`/`residents`/`jobs`
  and drop demand-less points.
- **`routes`** routes every pop on OSRM (real `drivingSeconds`/`drivingDistance`),
  drops car trips under `RMSP_MIN_DRIVING_DISTANCE_M` and strips `drivingPath`:
  game 1.8 only shows car routes for its own cities (`map://paths/...` answers
  404 for modded ones), so the geometry is dead weight. The OSRM car profile is
  located via `brew --prefix osrm-backend`.
- **Buildings pre-filter**: drops Overture buildings under
  `RMSP_BLDG_PREFILTER_M2` before depot's mapshaper step, which otherwise OOMs on
  the whole metro. Keep it below `RMSP_BLDG_AREA_MIN_M2` so depot's own filter
  still makes the final cut.
- **Buildings**: the index foundation field is the **foundation depth**
  (basement levels) the game reads when tunnelling under buildings — unrelated
  to above-ground floor count.
- **`rmsp bundle`** writes `dist/<CODE>-<version>.zip` laid out like the game's
  data folder (`mods/rmsp/`, `cities/data/<CODE>/`). `rmsp install` copies the
  same files and refuses to replace a folder with Railyard's `.railyard_asset`
  marker. The game discovers a new mod disabled; it has to be enabled in the
  mod manager (or `window.electron.setModEnabled("rmsp", true)` over CDP). `population` defaults to the simulated Σ `pop.size`
  (`RMSP_POPULATION` overrides).
- **Testing in the game**: the game here is production for the owner; snapshot
  `settings.json` before a live test and restore exactly that afterwards.
- User-facing strings (README, mod description, changelog) are in Portuguese
  since the source data and primary audience are Brazilian; code identifiers
  and this file are in English.
