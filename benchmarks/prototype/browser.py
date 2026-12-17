"""Static localhost trial. Uses a temporary directory with synthetic data only."""

import hashlib
import json
import shutil
import struct
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import zarr
from playwright.sync_api import sync_playwright


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "public,max-age=3600")
        super().end_headers()


def geometry(root):
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {"geometry": {"encoding": "WKB", "geometry_types": ["Point"]}},
    }
    pts = [
        struct.pack("<BIdd", 1, 1, 7 + i % 64 / 128, 46 + i // 64 / 128)
        for i in range(4096)
    ]
    tab = pa.table({"id": np.arange(4096, dtype="i4"), "geometry": pts})
    pq.write_table(
        tab.replace_schema_metadata({b"geo": json.dumps(geo).encode()}),
        root / "roads.parquet",
    )


def fields():
    t, p, m = np.ogrid[:48, :4096, :21]
    temp = 5 * np.sin(t * np.pi / 12) + (p % 64) / 20 - 2 + m / 10 - p // 64 / 16
    film = np.clip(0.24 * np.cos((p // 64 + m - t) / 11) + 0.03, 0, None)
    return np.stack([temp, film], axis=-1).astype("<f4")


def write(path, kind, x):
    path.mkdir(parents=True)
    tic = perf_counter()
    if kind == "zarr":
        a = zarr.create_array(
            str(path),
            shape=x.shape,
            dtype=x.dtype,
            chunks=(4, 256, x.shape[2], 2),
            compressors=[zarr.codecs.GzipCodec(level=1)],
            zarr_format=3,
        )
        a[:] = x
    else:
        for t in range(12):
            for p in range(16):
                data = x[t * 4 : t * 4 + 4, p * 256 : p * 256 + 256].ravel()
                pq.write_table(
                    pa.table({"value": data}),
                    path / f"{t}-{p}.parquet",
                    compression="snappy",
                    use_dictionary=False,
                )
    dt = perf_counter() - tic
    files = [f.stat().st_size for f in path.rglob("*") if f.is_file()]
    return dict(write_s=dt, disk_bytes=sum(files), files=len(files))


def exercise(browser, url, product, kind, x):
    rows = []
    for trial in range(3):
        for spans in [
            [
                ("map", [6, 7, 192, 320]),
                ("repeat", [6, 7, 192, 320]),
                ("next", [7, 8, 192, 320]),
            ],
            [("point", [0, 48, 291, 292])],
        ]:
            page = browser.new_page()
            page.on("requestfailed", lambda request: print(request.url,request.failure))
            page.goto(url)
            page.evaluate("prepare()")
            for case, span in spans:
                a, b, c, d = span
                expected = x[a:b, c:d]
                result = page.evaluate(
                    "query", dict(kind=kind, product=product, span=span)
                )
                assert (
                    result.pop("digest")
                    == hashlib.sha256(expected.tobytes()).hexdigest()
                )
                if product == "members":
                    assert result["joint"] == np.mean(
                        (expected[..., 0] <= 0) & (expected[..., 1] > 0.05)
                    )
                rows.append(dict(case=case, trial=trial, **result))
            page.context.close()
    return rows


def benchmark(root):
    geometry(root)
    shutil.copy("../../.work/trial.js", root / "trial.js")
    (root / "index.html").write_text('<script src="trial.js"></script>')
    ThreadingHTTPServer.request_queue_size = 64
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Static, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    data = fields()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome", args=["--enable-precise-memory-info"]
        )
        report = dict(chrome=browser.version, results={})
        for product, x in [
            ("members", data),
            ("summary", data.mean(axis=2, keepdims=True)),
        ]:
            for kind in ("parquet", "zarr"):
                info = write(root / product / kind, kind, x)
                print(product, kind, info, flush=True)
                info["reads"] = exercise(
                    browser, f"http://127.0.0.1:{server.server_port}/", product, kind, x
                )
                report["results"][product + "-" + kind] = info
        browser.close()
    server.shutdown()
    server.server_close()
    Path("results").mkdir(exist_ok=True)
    Path("results/browser.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        benchmark(Path(d))
