"""Fetch the pre-built RMSP demand from the demand-data GitHub release.

The demand comes from the separate ``subway-builder-rmsp-demand-data`` project, published
as one zip per sizing (5% to 100% of the observed trips). This step downloads the package
named by ``RMSP_DEMAND_URL`` and keeps its ``demand_data.json.gz`` in ``data/build/`` for
the special-demand and routing steps. A plain ``demand_data.json.gz`` asset works too.
"""

from __future__ import annotations

import gzip
import io
import json
import logging
import urllib.request
import zipfile

from rmsp.config import settings

log = logging.getLogger(__name__)

DEMAND_MEMBER = "demand_data.json.gz"


def gzipped_demand(asset: bytes) -> bytes:
    """The gzipped demand inside a release asset: a sizing zip or the bare ``.json.gz``."""
    if not zipfile.is_zipfile(io.BytesIO(asset)):
        return asset
    with zipfile.ZipFile(io.BytesIO(asset)) as package:
        return package.read(DEMAND_MEMBER)


def fetch() -> None:
    settings.ensure_dirs()
    url = settings.demand_release_url
    log.info("fetching demand: %s", url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request) as response:  # noqa: S310
        compressed = gzipped_demand(response.read())
    raw = gzip.decompress(compressed)
    demand = json.loads(raw)
    (settings.build_dir / "demand_data.json").write_bytes(raw)
    (settings.build_dir / "demand_data.json.gz").write_bytes(compressed)
    log.info(
        "demand -> demand_data.json (%.1f MB, %d points, %d pops)",
        len(raw) / 1e6,
        len(demand["points"]),
        len(demand["pops"]),
    )
