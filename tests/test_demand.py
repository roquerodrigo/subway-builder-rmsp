import gzip
import io
import zipfile

from rmsp.demand import DEMAND_MEMBER, gzipped_demand


def test_gzipped_demand_reads_the_sizing_zip():
    compressed = gzip.compress(b'{"points": [], "pops": []}')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr(DEMAND_MEMBER, compressed)
        package.writestr("config.json", "{}")
    assert gzipped_demand(buffer.getvalue()) == compressed


def test_gzipped_demand_keeps_a_bare_gzip():
    compressed = gzip.compress(b'{"points": [], "pops": []}')
    assert gzipped_demand(compressed) == compressed
