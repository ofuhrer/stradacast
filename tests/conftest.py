from datetime import UTC, datetime

import pytest

from examples.synthetic import fixture_messages
from stradacast.grib import Request


@pytest.fixture
def request_ch1():
    return Request("ch1", datetime(2026, 1, 1, tzinfo=UTC), 2, True)


@pytest.fixture
def gribs(tmp_path, request_ch1):
    f = tmp_path / "renamed.bin"
    f.write_bytes(b"".join(v for _, v in fixture_messages(request_ch1)))
    return f
