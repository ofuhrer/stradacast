"""Snapshot rolling SwissMetNet observations for a separate, offline diagnostic."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from stradacast.ogd import checksum

from .station_forecast import geometry

BASE = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"


def asset(site: str, frequency: str, series: str = "now") -> str:
    return f"ogd-smn_{site.lower()}_{frequency}_{series}.csv"


def recent_tail(url: str, destination: Path) -> dict:
    """Save the CSV header and complete rows at the end of one version."""
    limit = 65536
    with urlopen(
        Request(url, headers={"Range": "bytes=0-4095"}), timeout=30
    ) as response:
        head = response.read(4097)
        etag = response.headers.get("ETag")
        span = re.fullmatch(
            r"bytes 0-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", "")
        )
        if (
            response.status != 206
            or not etag
            or not span
            or len(head) != int(span[1]) + 1
            or len(head) > 4096
            or b"\n" not in head
        ):
            raise ValueError(f"Invalid header range for {url}")
        size = int(span[2])
    start = max(0, size - limit)
    request = Request(
        url, headers={"Range": f"bytes={start}-{size - 1}", "If-Match": etag}
    )
    with urlopen(request, timeout=30) as response:
        tail = response.read(limit + 1)
        if (
            response.status != 206
            or response.headers.get("ETag") != etag
            or response.headers.get("Content-Range")
            != f"bytes {start}-{size - 1}/{size}"
            or len(tail) != size - start
        ):
            raise ValueError(f"Inconsistent version or range for {url}")
        # The first line may start in the middle of a record.
        header = head.partition(b"\n")[0]
        if b";" not in header or b"\n" not in tail:
            raise ValueError(f"Invalid CSV for {url}")
        destination.write_bytes(header + b"\n" + tail.partition(b"\n")[2])
        return dict(
            status=206,
            url=url,
            etag=etag,
            modified=response.headers.get("Last-Modified"),
            start=start,
            size=size,
            sha256=checksum(destination),
        )


def retrieve(url: str, destination: Path) -> dict:
    """Record an absent asset separately from network or throttling errors."""
    for attempt in range(4):
        try:
            if url.endswith("_recent.csv"):
                return recent_tail(url, destination)
            with urlopen(url, timeout=30) as response:
                body = response.read(4 * 1024**2 + 1)
                if (
                    not body
                    or len(body) > 4 * 1024**2
                    or b";" not in body.splitlines()[0]
                ):
                    raise ValueError(f"Unexpected SwissMetNet response for {url}")
                destination.write_bytes(body)
                return dict(
                    status=200,
                    url=url,
                    modified=response.headers.get("Last-Modified"),
                    sha256=checksum(destination),
                )
        except HTTPError as error:
            if error.code == 404:
                return dict(status=404, url=url)
            if error.code not in {412, 429, 500, 502, 503, 504} or attempt == 3:
                raise
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
        sleep(2 ** (attempt + 1))
    raise RuntimeError("Failed to retrieve SwissMetNet file")


def snapshot(stations: Path, destination: Path, *, recent: bool = False) -> None:
    """Resume a partial collection only when its metadata and files still match."""
    series = "recent" if recent else "now"
    points = geometry(stations)
    destination.mkdir(exist_ok=True, parents=True)
    index = destination / "snapshot.json"
    if index.exists():
        raise FileExistsError(
            "Use the existing complete snapshot or choose a new directory"
        )
    journal = destination / "partial.json"
    source = checksum(stations)
    metadata: dict = (
        json.loads(journal.read_text())
        if journal.exists()
        else dict(
            attribution="Source: MeteoSwiss",
            series=series,
            started=datetime.now(UTC).isoformat(),
            stations_sha256=source,
            files={},
        )
    )
    if metadata["stations_sha256"] != source or metadata.get("series", "now") != series:
        raise ValueError("Station inventory changed")
    files = metadata["files"]
    for point in points:
        for freq in ("t", "h"):
            name = asset(point.id, freq, series)
            path = destination / name
            if name in files:
                if (
                    files[name]["status"] in (200, 206)
                    and checksum(path) != files[name]["sha256"]
                ):
                    raise ValueError(f"Changed measurement file {name}")
                continue
            url = f"{BASE}/{point.id.lower()}/{name}"
            files[name] = dict(
                **retrieve(url, path), fetched=datetime.now(UTC).isoformat()
            )
            tmp = destination / "partial.tmp"
            tmp.write_text(json.dumps(metadata, indent=2) + "\n")
            tmp.replace(journal)
            sleep(0.3)
    journal.replace(index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stations", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--recent-tail",
        action="store_true",
        help="Keep the last complete records of each year-to-date file",
    )
    args = parser.parse_args()
    snapshot(args.stations, args.destination, recent=args.recent_tail)
