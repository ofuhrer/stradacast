"""Fetch selected swisstopo layers into local storage."""

import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

import fsspec

from .ogd import ROOT, AcquisitionError, _request, checksum


def roads(cache: Path, edition: str = "2026-02") -> Path:
    """Stream only road shapefile entries. Verify ZIP CRC and save source hashes."""
    base = "ch.swisstopo.swisstlm3d"
    item = f"swisstlm3d_{edition}"
    folder = cache / item
    target = folder / "roads.shp"
    if target.is_file() and (folder / "sources.json").is_file():
        meta = json.loads((folder / "sources.json").read_text())
        if all(
            (folder / k).stat().st_size == v["size"] for k, v in meta["files"].items()
        ):
            return target
        raise AcquisitionError("Incomplete road cache. Rebuild the edition directory.")
    with _request(f"{ROOT}/collections/{base}/items/{item}") as reply:
        asset = json.load(reply)["assets"][f"{item}_2056_5728.shp.zip"]
    cache.mkdir(parents=True, exist_ok=True)
    with (
        fsspec.open(asset["href"], "rb", block_size=16 * 1024 * 1024) as remote,
        ZipFile(remote) as archive,
    ):
        entries = {
            Path(n).suffix.lower(): n
            for n in archive.namelist()
            if n.replace(chr(92), "/")
            .split("/")[-1]
            .lower()
            .startswith("swisstlm3d_tlm_strasse.")
            and Path(n).suffix.lower() in (".shp", ".shx", ".dbf", ".cpg", ".prj")
        }
        if len(entries) != 5:
            raise AcquisitionError("Road archive layout changed.")
        total = sum(archive.getinfo(n).file_size for n in entries.values())
        if shutil.disk_usage(cache).free < total + 1024**3:
            raise OSError("Insufficient local storage to unpack the road layer.")
        folder.mkdir(exist_ok=True)
        hashes = {}
        for suffix, name in sorted(entries.items()):
            path = target.with_suffix(suffix)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                partial = Path(tmp) / path.name
                with archive.open(name) as src, partial.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                hashes[path.name] = dict(
                    size=partial.stat().st_size, sha256=checksum(partial)
                )
                partial.replace(path)
        (folder / "sources.json").write_text(
            json.dumps(dict(source=asset["href"], files=hashes), indent=2)
        )
    return target


def _download(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            temp = Path(tmp) / path.name
            with _request(url) as src, temp.open("wb") as dest:
                shutil.copyfileobj(src, dest)
                if src.getheader("Content-Length") and dest.tell() != int(
                    src.getheader("Content-Length")
                ):
                    raise AcquisitionError(f"Truncated {path.name}")
            temp.replace(path)
    return path


def boundaries(cache: Path) -> Path:
    """Retrieve the 2026 municipal boundaries, including Liechtenstein."""
    name = "swissboundaries3d_2026-01"
    key = name + "_2056_5728.gpkg.zip"
    path = cache / key
    if not path.exists():
        with _request(
            f"{ROOT}/collections/ch.swisstopo.swissboundaries3d/items/{name}"
        ) as req:
            _download(json.load(req)["assets"][key]["href"], path)
    return path


def tiles(
    cache: Path, bbox: tuple[float, float, float, float], surface: bool = False
) -> list[Path]:
    """Discover newest raster per LV95 kilometre tile. Retain the resolved list."""
    import hashlib
    from concurrent.futures import ThreadPoolExecutor

    name = "swisssurface3d-raster" if surface else "swissalti3d"
    suffix = "_0.5_2056_5728.tif" if surface else "_2_2056_5728.tif"
    box = ",".join(f"{v:.7f}" for v in bbox)
    key = hashlib.sha256((name + box).encode()).hexdigest()
    manifest = cache / f"{key}.json"
    cache.mkdir(exist_ok=True, parents=True)
    if not manifest.exists():
        url = f"{ROOT}/collections/ch.swisstopo.{name}/items?limit=100&bbox={box}"
        table = {}
        while url:
            with _request(url) as req:
                page = json.load(req)
            for feature in page["features"]:
                item = feature["id"]
                tile = item.split("_")[-1]
                asset = feature["assets"].get(item + suffix)
                if asset and (tile not in table or item > table[tile][0]):
                    table[tile] = [item, asset["href"]]
            url = next(
                (link["href"] for link in page["links"] if link["rel"] == "next"), ""
            )
        manifest.write_text(json.dumps(table, sort_keys=True))
    with ThreadPoolExecutor(3) as pool:
        return list(
            pool.map(
                lambda row: _download(row[1], cache / (row[0] + suffix)),
                json.loads(manifest.read_text()).values(),
            )
        )
