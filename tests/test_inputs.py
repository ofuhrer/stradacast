import json
import socket
from dataclasses import replace
from datetime import datetime
from io import BytesIO

import numpy as np
import pytest

from examples.synthetic import encode, fixture_messages
from stradacast import ogd
from stradacast.config import Config
from stradacast.grib import InputError, files, index, interval
from stradacast.snow import SnowLimit, classify_limit, wet_bulb


def test_local(gribs, request_ch1, monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *a: pytest.fail("network access"))
    x = index(request_ch1, files(gribs.parent))
    np.testing.assert_allclose(interval(x, "ASOD_S", 2, 0)[0], 300)
    np.testing.assert_allclose(interval(x, "TOT_PREC", 2, 0)[0], 0.2, atol=1e-6)
    assert x["T_2M", 1, 0].read(np.array([2])).tolist() == [273.0]
    with pytest.raises(InputError, match="out of bounds"):
        x["PS", 1, 0].read(np.array([-1]))
    with pytest.raises(InputError, match="Duplicate"):
        index(request_ch1, [gribs, gribs])
    with pytest.raises(InputError, match="missing T_2M"):
        index(replace(request_ch1, cycle=request_ch1.cycle.replace(day=2)), [gribs])
    with pytest.raises(InputError, match="member 1"):
        index(replace(request_ch1, control=False), [gribs])


def test_grid(tmp_path, request_ch1):
    path = tmp_path / "wrong"
    path.write_bytes(encode("PS", 1, 0) + encode("CLAT", 0, 0, grid="b" * 32))
    with pytest.raises(InputError, match="Incompatible grid"):
        index(request_ch1, [path])


def test_ogd(tmp_path, request_ch1, monkeypatch):
    r = replace(request_ch1, hours=1)
    messages = dict(fixture_messages(r))

    class Reply(BytesIO):
        def getheader(self, name):
            return None

    def serve(url, body=None):
        if body:
            props = body.copy()
            c = props.pop("collections")[0]
            h = int(props["forecast:horizon"][4:6])
            props["datetime"] = r.cycle.replace(hour=h).isoformat()
            entry = dict(
                collection=c,
                properties=props,
                assets={"a": {"href": f"{h}-{props['forecast:variable']}?Signature=a"}},
            )
            return Reply(json.dumps({"features": [entry, entry]}).encode())
        if url.startswith(ogd.ROOT):
            return Reply(
                b'{"assets":{"horizontal_constants_icon-ch1-eps.grib2":{"href":"grid"}}}'
            )
        if url == "grid":
            return Reply(
                b"".join(
                    v
                    for k, v in messages.items()
                    if k[0] in ("CLON", "CLAT", "HSURF", "FR_LAND")
                )
            )
        h, f = url.split("?")[0].split("-")
        return Reply(messages[f, int(h), 0])

    monkeypatch.setattr(ogd, "_request", serve)
    a = index(r, r.download(tmp_path))
    monkeypatch.setattr(ogd, "_request", lambda *a: pytest.fail("network access"))
    assert index(r, r.download(tmp_path)) == index(r, files(tmp_path)) == a
    a["PS", 1, 0].path.write_bytes(b"broken")
    with pytest.raises(ogd.AcquisitionError, match="checksum"):
        list(r.download(tmp_path))


def test_config(tmp_path):
    base = tmp_path / "base.toml"
    base.write_text(
        '[execution]\nhours=12\ncontrol=true\n[weather]\nloader="directory"'
    )
    f = tmp_path / "main.toml"
    f.write_text('include=["base.toml"]\n[execution]\nhours=3')
    cfg = Config.load(f, execution={"hours": 2})
    r = cfg.plan("icon-ch1-eps", datetime.fromisoformat("2026-01-01T01:00+01:00"))
    assert r.hours == 2 and r.cycle.hour == 0 and r.control
    assert cfg.weather.path == tmp_path / "weather"
    with pytest.raises(ValueError, match="time zone"):
        cfg.plan("ch1", datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="deterministic"):
        Config.load(f, execution={"ensemble": "single"}, output={"products": "both"})
    with pytest.raises(ValueError):
        Config.load(f, weather={"typo": True})
    base.write_text('include=["main.toml"]')
    with pytest.raises(ValueError, match="Cyclic"):
        Config.load(f)


def test_snow_limit():
    x = np.array([np.nan, np.nan, 1300])
    lat = np.array([47, 50, 47])
    lon = np.full(3, 8.0)
    assert classify_limit(x, lat, lon).tolist() == [
        SnowLimit.LIKELY_BELOW_TERRAIN,
        SnowLimit.UNRESOLVED,
        0,
    ]
    assert classify_limit(x, lat, lon, np.array([2.0, -1.0, 3.0])).tolist() == [2, 3, 0]
    assert (
        abs(wet_bulb(np.array([273.15]), np.array([100000]), np.array([0.00381]))[0])
        < 0.1
    )


def test_negative_direct_preserves_total(gribs, request_ch1, monkeypatch):
    from stradacast import forcing

    x = index(request_ch1, [gribs])
    changes = {"ASWDIR_S": -18.0, "ASWDIFD_S": 318.0}

    def negative(messages, field, hour, member, indices, **kwargs):
        v, e = interval(messages, field, hour, member, indices, **kwargs)
        if hour == 2 and field in changes:
            v[:] = changes[field]
        return v, e

    monkeypatch.setattr(forcing, "interval", negative)
    out = forcing.normalized(request_ch1, x, np.array([0, 3])).sel(hour=2)
    np.testing.assert_allclose(out.ASWDIR_S, 0)
    np.testing.assert_allclose(out.direct_adjustment, 18)
    np.testing.assert_allclose(out.ASWDIFD_S, out.ASOD_S)
    changes["ASWDIFD_S"] -= 1
    with pytest.raises(InputError, match="closure"):
        forcing.normalized(request_ch1, x, np.array([0]))


def test_native_spill_matches_memory(tmp_path, gribs, request_ch1, monkeypatch):
    from types import SimpleNamespace

    import xarray as xr

    from stradacast import execution
    from stradacast.execution import Cycle
    from stradacast.storage import StorageError

    x = index(request_ch1, [gribs])
    mapping = np.array([1, 2, 1, 3, 0])
    ram, disk = [Cycle(request_ch1, x, mapping) for _ in range(2)]
    ram.decode(10**6, tmp_path / "unused")
    disk.decode(1, tmp_path / "tmp")
    xr.testing.assert_identical(ram.read(slice(None)), disk.read(slice(None)))
    assert not (tmp_path / "unused").exists()
    monkeypatch.setattr(
        execution.shutil, "disk_usage", lambda p: SimpleNamespace(free=0)
    )
    with pytest.raises(StorageError, match="temporary forcing"):
        disk.decode(1, tmp_path / "nospace")


def test_positive_leads_only(tmp_path, request_ch1, gribs, monkeypatch):
    from stradacast import grib
    from stradacast.forcing import normalized

    extra = tmp_path / "analysis"
    extra.write_bytes(encode("T_2M", 0, 0, grid="b" * 32) + encode("PS", 0, 0))
    expected = index(request_ch1, [gribs])
    assert index(request_ch1, [extra, gribs]) == expected
    assert all(h > 0 or f in grib.GRID for f, h, _ in expected)
    ds = normalized(request_ch1, expected, np.array([1, 3]))
    for f in grib.INSTANT:
        np.testing.assert_equal(ds[f].values[..., 0], ds[f].values[..., 1])
    for f in grib.INTERVAL:
        assert np.isnan(ds[f].values[..., 0]).all()
    np.testing.assert_allclose(ds.TOT_PREC.values[..., 1], 0.2, atol=1e-6)
    monkeypatch.setattr(grib, "fetch", lambda *args: args)
    for adv in (False, True):
        for model in grib.MODELS:
            request = replace(request_ch1, model=model, advanced=adv, control=False)
            assert all(len(x) == 4 or x[4] > 0 for x in request.download(tmp_path))


def test_one_native_read_per_field_member_and_selection(
    tmp_path, request_ch1, monkeypatch
):
    from collections import Counter

    import xarray as xr

    from stradacast import forcing
    from stradacast.grib import MEANS, SUMS, Message

    request = replace(request_ch1, hours=3, control=False)
    path = tmp_path / "cycle.grib2"
    path.write_bytes(b"".join(x for _, x in fixture_messages(request)))
    inventory = index(request, [path])
    calls = Counter()
    read = Message.read

    def counted(self, indices):
        calls[self.offset] += 1
        return read(self, indices)

    monkeypatch.setattr(Message, "read", counted)
    selectors = [np.array([0, 2]), np.array([1, 3])]
    observed = [forcing.normalized(request, inventory, ix) for ix in selectors]
    assert calls == Counter({msg.offset: len(selectors) for msg in inventory.values()})

    def separate(messages, field, h, m, indices, *, _previous):
        assert not _previous
        return interval(messages, field, h, m, indices)

    monkeypatch.setattr(forcing, "interval", separate)
    for ix, ds in zip(selectors, observed, strict=True):
        xr.testing.assert_identical(ds, forcing.normalized(request, inventory, ix))
    for member in request.members:
        previous = {}
        for hour in range(1, request.hours + 1):
            for name in MEANS + SUMS:
                args = inventory, name, hour, member, selectors[0]
                values, err = interval(*args, _previous=previous)
                expected, bound = interval(*args)
                np.testing.assert_array_equal(values, expected)
                assert err == bound
            assert len(previous) <= len(MEANS + SUMS)
            assert all(key[1] == hour for key in previous)


def test_sequential_intervals_check_aggregation_even_with_previous_values(
    gribs, request_ch1
):
    inventory = index(request_ch1, [gribs])
    first = ("TOT_PREC", 1, 0)
    previous = {}
    interval(inventory, *first, _previous=previous)
    inventory[first] = replace(inventory[first], start=1)
    with pytest.raises(InputError, match="Inconsistent aggregation"):
        interval(inventory, "TOT_PREC", 2, 0, _previous=previous)


def rewrite_grib(message, **changes):
    import eccodes as ec

    handle = ec.codes_new_from_message(message)
    try:
        for k, v in changes.items():
            ec.codes_set(handle, k, v)
        return ec.codes_get_message(handle)
    finally:
        ec.codes_release(handle)


def test_static_inventory_and_exact_cycle(request_ch1, tmp_path):
    from stradacast.grib import scan

    f = tmp_path / "constant"
    for msg in [
        encode("CLAT", 2, 0),
        encode("CLON", 0, 3),
        rewrite_grib(encode("T_2M", 1, 0), second=30),
    ]:
        f.write_bytes(msg)
        with pytest.raises(InputError, match="static|time support"):
            list(scan(request_ch1, f))
    f.write_bytes(
        rewrite_grib(
            encode("CLAT", 0, 0), dataDate=20250101, indicatorOfUnitOfTimeRange=0
        )
    )
    assert [key for key, _ in scan(request_ch1, f)] == [("CLAT", 0, 0)]


def test_history_duplicate_grid(request_ch1, tmp_path, gribs):
    earlier = tmp_path / "earlier.grib2"
    earlier.write_bytes(encode("CLAT", 0, 0) + encode("T_2M", 1, 0, hour=6))
    assert index(request_ch1, [earlier, gribs])["CLAT", 0, 0].path == earlier
    for msg in [encode("CLAT", 0, 0, grid="b" * 32), encode("T_2M", 1, 0)]:
        earlier.write_bytes(msg)
        with pytest.raises(InputError, match="Duplicate"):
            index(request_ch1, [earlier, gribs])


@pytest.mark.parametrize("bad", [True, False, "1", 1.0])
def test_member_ids_require_integers(bad):
    from stradacast.config import Output

    with pytest.raises(ValueError):
        Output.model_validate(dict(members=[bad]))
