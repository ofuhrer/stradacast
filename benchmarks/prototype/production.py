"""Serve only public-format pilot tables on localhost and verify reductions in Chrome."""

import json
import shutil
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright
from browser import Static


def check(run: Path, network: Path) -> dict:
    meta = json.loads((run / "manifest.json").read_text())
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "index.html").write_text('<script src="trial.js"></script>')
        shutil.copy("../../.work/trial.js", root)
        shutil.copy(network / meta["network_version"] / "samples.parquet", root)
        for group in ("members", "summaries", "events"):
            (root / group).symlink_to(
                (run / "natural" / group).resolve(), target_is_directory=True
            )
        ThreadingHTTPServer.request_queue_size = 64
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Static, directory=temp)
        ) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as p:
                    b = p.chromium.launch(channel="chrome")
                    page = b.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    row = page.evaluate("validateForecast()")
                    b.close()
                    return dict(model=meta["model"], cycle=meta["init_time"], **row)
            finally:
                server.shutdown()


if __name__ == "__main__":
    print(
        json.dumps(
            [check(Path(run), Path(sys.argv[1])) for run in sys.argv[2:]], indent=2
        )
    )
