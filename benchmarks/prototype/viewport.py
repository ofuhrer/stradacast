"""Stage one real road viewport and its original Zarr chunks, then read in Chrome."""

import argparse
import hashlib
import json
import shutil
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import zarr


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stage(network, run, output):
    # Use the national run's original row numbers. Clipping and preparing
    # a new road network would change both boundaries and sample identity.
    meta = json.loads((run / "manifest.json").read_text())
    source = network / meta["network_version"]
    begin = perf_counter()
    table = pq.read_table(
        source / "samples.parquet",
        columns=["sample_id", "geometry", "lon", "lat", "supported"],
    )
    x, y = table["lon"].to_numpy(), table["lat"].to_numpy()
    indices = np.flatnonzero(
        (x >= 9.440924721883212)
        & (x <= 9.590091840471052)
        & (y >= 47.09293487266346)
        & (y <= 47.2034537160969)
    )
    assert len(table) == meta["samples"] and 0 < len(indices) < len(table)
    tile = table.take(indices).append_column("row", pa.array(indices.astype("i4")))
    output.mkdir()
    pq.write_table(tile, output / "samples.parquet")
    select_seconds = perf_counter() - begin
    base = run / "natural" / "members"
    ids = zarr.open_array(str(base / "member"), mode="r")[:]
    assert ids.tolist() == meta["expected_members"]
    shutil.copytree(base / "member", output / "member")
    expected = []
    for name in ("state", "conditions"):
        array = zarr.open_array(str(base / name), mode="r")
        n, members, times = array.shape
        rows, width, steps = array.chunks
        assert (n, members) == (len(table), len(ids)) and width == members
        assert steps >= 2 and times >= 2 and array.dtype == np.uint8
        blocks = np.unique(indices // rows)
        (output / name).mkdir()
        shutil.copyfile(base / name / "zarr.json", output / name / "zarr.json")
        for block in blocks:
            key = Path(name, "c", str(block), "0", "0")
            if (base / key).exists():
                (output / key).parent.mkdir(parents=True)
                shutil.copyfile(base / key, output / key)
        expected.append(array.oindex[indices, :, :2])
    report = dict(
        model=meta["model"],
        cycle=meta["init_time"],
        network=meta["network_version"],
        samples=len(indices),
        supported=int(tile["supported"].to_numpy().sum()),
        members=len(ids),
        index_s=select_seconds,
        bytes_staged=sum(p.stat().st_size for p in output.rglob("*") if p.is_file()),
        hashes=[
            digest(b"".join(a[:, :, slot].tobytes() for a in expected))
            for slot in range(2)
        ],
    )
    (output / "expected.json").write_text(json.dumps(report, indent=2))


def layout(folder, root, rows, steps, compression):
    """Repack only the chunks needed by the two frames for a browser trial."""
    indices = pq.read_table(folder / "samples.parquet", columns=["row"])[
        "row"
    ].to_numpy()
    codec = {"gzip": zarr.codecs.GzipCodec, "zstd": zarr.codecs.ZstdCodec}[compression](
        level=1
    )
    members = zarr.open_array(str(folder / "member"), mode="r")
    zarr.create_array(
        str(root / "member"),
        data=members[:],
        chunks=members.chunks,
        compressors=[codec],
        zarr_format=3,
    )
    for name in ("state", "conditions"):
        source = zarr.open_array(str(folder / name), mode="r")
        size, members, times = source.chunks
        if rows < 1 or steps < 2 or size % rows or times % steps:
            raise ValueError(
                "Choose divisors of the original chunks and at least two times"
            )
        target = zarr.create_array(
            str(root / name),
            shape=source.shape,
            dtype=source.dtype,
            chunks=(rows, members, steps),
            compressors=[codec],
            zarr_format=3,
        )
        for block in np.unique(indices // size):
            start = int(block) * size
            stop = min(start + size, source.shape[0])
            target[start:stop, :, :steps] = source[start:stop, :, :steps]


def read(folder, chunks=None, compression=None):
    from browser import Static
    from playwright.sync_api import sync_playwright

    report = json.loads((folder / "expected.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if chunks is None and compression:
            raise ValueError("Use --chunks POINTS TIMES when overriding compression")
        if chunks is None:
            for name in ("member", "state", "conditions"):
                shutil.copytree(folder / name, root / name)
        else:
            report["compression"] = compression or "gzip"
            layout(folder, root, *chunks, report["compression"])
            report["trial_points_times"] = chunks
            report["original_bytes_staged"] = report.pop("bytes_staged")
        shutil.copyfile(folder / "samples.parquet", root / "samples.parquet")
        shutil.copyfile("../../.work/trial.js", root / "trial.js")
        (root / "index.html").write_text('<script src="trial.js"></script>')
        ThreadingHTTPServer.request_queue_size = 64
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Static, directory=tmp)
        ) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel="chrome")
                    report["chrome"] = browser.version
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    result = page.evaluate("roadViewport()")
                    browser.close()
            finally:
                server.shutdown()
    for k in ("samples", "supported", "members"):
        assert result[k] == report[k]
    for frame in result["frames"]:
        assert frame["digest"] == report["hashes"][frame["slot"]]
    report["browser"] = result
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prepare = sub.add_parser("stage")
    for name in ("network", "run", "output"):
        prepare.add_argument(name, type=Path)
    viewer = sub.add_parser("read")
    viewer.add_argument("directory", type=Path)
    viewer.add_argument("--chunks", nargs=2, type=int, metavar=("POINTS", "TIMES"))
    viewer.add_argument("--compression", choices=["gzip", "zstd"])
    args = parser.parse_args()
    if args.action == "stage":
        stage(args.network, args.run, args.output)
    else:
        print(json.dumps(read(args.directory, args.chunks, args.compression), indent=2))
