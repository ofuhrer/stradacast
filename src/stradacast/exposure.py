"""Static exposure in LV95. Azimuth bins start at north and run clockwise."""

import hashlib
import json
import tempfile
from pathlib import Path

import geopandas as gp
import numpy as np
import shapely as sh
from rasterio.merge import merge

from .config import Geography
from .geography import TO_WGS, prepare_samples
from .ogd import checksum
from .swiss import tiles

AZIMUTHS = np.arange(0, 360, 15)
TERRAIN_M = np.geomspace(15, 3000, 70)
LOCAL_M = np.geomspace(3, 200, 64)
RAY_VERSION = "lv95-rays-3"
VERSION = RAY_VERSION + "-portals-2"


def horizon(
    xyz: np.ndarray, paths: list[Path], distances: np.ndarray, resolution: float
) -> tuple[np.ndarray, np.ndarray]:
    """Return positive obstruction angles (degrees) and incomplete-ray flags."""
    angles = np.zeros((len(xyz), len(AZIMUTHS)), dtype="f4")
    if not paths:
        return angles, np.ones(len(xyz), bool)
    x, y, z = xyz.T
    r = float(distances.max() + resolution)
    bounds = (
        float(x.min() - r),
        float(y.min() - r),
        float(x.max() + r),
        float(y.max() + r),
    )
    data, transform = merge(
        paths,
        bounds=bounds,
        res=resolution,
        # Swiss LV95 rasters use a common pixel lattice. Keep its origin
        # independent of which other road points share this read window.
        target_aligned_pixels=True,
        nodata=np.nan,
        dtype="float32",
        indexes=[1],
    )
    radians = np.radians(AZIMUTHS[:, None])
    dx, dy = distances * np.sin(radians), distances * np.cos(radians)
    missing = np.zeros(len(xyz), bool)
    for start in range(0, len(xyz), 256):
        s = slice(start, start + 256)
        cols = np.floor((x[s, None, None] + dx - transform.c) / transform.a).astype(int)
        rows = np.floor((y[s, None, None] + dy - transform.f) / transform.e).astype(int)
        sampled = data[0, rows, cols]
        missing[s] = ~np.isfinite(sampled).all(axis=(1, 2))
        slopes = (sampled - z[s, None, None]) / distances
        angles[s] = np.rad2deg(np.arctan(np.fmax.reduce(slopes, axis=2, initial=0)))
    return angles, missing


def _tile_list(xyz: np.ndarray, cache: Path, surface: bool) -> list[Path]:
    pad = 200 if surface else 3000
    x, y, _ = xyz.T
    box = TO_WGS.transform_bounds(
        x.min() - pad, y.min() - pad, x.max() + pad, y.max() + pad
    )
    return tiles(cache, box, surface)


def exposure(
    points: gp.GeoDataFrame, cache: Path, mode: str
) -> tuple[gp.GeoDataFrame, dict[str, str]]:
    xyz = np.column_stack((sh.get_coordinates(points.geometry), points.elevation))
    angles = np.zeros((len(points), len(AZIMUTHS)), dtype="f4")
    gaps = np.ones((len(points), 2), bool)
    sources: dict[str, str] = {}
    if mode != "open":
        groups = points.groupby(
            [np.floor(xyz[:, 0] / 2000), np.floor(xyz[:, 1] / 2000)]
        ).indices
        for ix in groups.values():
            for surf in [False, True] if mode == "surface" else [False]:
                paths = _tile_list(xyz[ix], cache, surf)
                h = hashlib.sha256(f"{RAY_VERSION}/{surf}".encode())
                h.update(xyz[ix].tobytes())
                for p in paths:
                    if p.name not in sources:
                        sources[p.name] = checksum(p)
                    h.update(sources[p.name].encode())
                f = cache / f"{h.hexdigest()}.npz"
                if not f.exists():
                    a, m = horizon(
                        xyz[ix],
                        paths,
                        LOCAL_M if surf else TERRAIN_M,
                        0.5 if surf else 2.0,
                    )
                    with tempfile.TemporaryDirectory(dir=cache) as temp:
                        part = Path(temp) / f.name
                        np.savez(part, angle=a, gaps=m)
                        part.replace(f)
                with np.load(f) as saved:
                    angles[ix] = np.maximum(angles[ix], saved["angle"])
                    gaps[ix, int(surf)] = saved["gaps"]
    result = points.copy()
    for j, d in enumerate(AZIMUTHS):
        result[f"horizon_{d:03}"] = angles[:, j]
    result["sky_view"] = np.mean(np.cos(np.radians(angles)) ** 2, axis=1)
    result["terrain_incomplete"] = gaps[:, 0]
    result["local_incomplete"] = gaps[:, 1]
    return gp.GeoDataFrame(result), sources


def _algorithm(selection: dict) -> str:
    clipped = any(
        selection.get(k)
        for k in ("bbox", "polygon_digest", "cantons", "municipalities")
    )
    if selection.get("road_plan_sha256"):
        return VERSION + "-road-plan-1"
    return VERSION + "-clip-2" if clipped else VERSION


def network_manifest(path: Path) -> dict:
    info = json.loads((path / "network.json").read_text())
    if (
        not isinstance(info, dict)
        or type(info.get("schema")) is not int
        or info["schema"] != 1
    ):
        raise ValueError(
            "Unsupported network schema. Run prepare in a fresh directory for version 1."
        )
    identity = {k: v for k, v in info.items() if k not in ("version", "checksums")}
    if (
        not isinstance(info.get("selection"), dict)
        or info.get("algorithm") != _algorithm(info["selection"])
        or info.get("version") != path.name
        or hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        != path.name
        or any(
            info.get("checksums", {}).get(f) != checksum(path / f)
            for f in ("roads.parquet", "samples.parquet")
        )
    ):
        raise ValueError(
            "Incompatible or damaged network. Prepare a fresh network directory."
        )
    return info


def prepare(cfg: Geography, cache: Path) -> Path:
    """Build an immutable network and return its version directory."""
    roads, points = prepare_samples(cfg, cache)
    points, sources = exposure(points, cache, cfg.exposure)
    selection = cfg.model_dump(mode="json", exclude={"network", "polygon", "road_plan"})
    if cfg.polygon:
        selection["polygon_digest"] = checksum(cfg.polygon)
    if not cfg.points:
        manifest = cache / "swisstlm3d_2026-02" / "sources.json"
        sources[manifest.parent.name] = checksum(manifest)
    if cfg.cantons or cfg.municipalities:
        boundary = cache / "swissboundaries3d_2026-01_2056_5728.gpkg.zip"
        sources[boundary.name] = checksum(boundary)
    metadata = {
        "schema": 1,
        "algorithm": _algorithm(selection),
        "points": len(points),
        "selection": selection,
        "sources": sources,
        "attribution": "Source: Federal Office of Topography swisstopo"
        if sources
        else "User points",
    }
    version = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
    root = cfg.network
    root.mkdir(parents=True, exist_ok=True)
    target = root / version
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp) / "version"
        if not target.exists():
            staging.mkdir()
            for name, frame in (("roads", roads), ("samples", points)):
                frame.to_parquet(
                    staging / f"{name}.parquet", index=False, schema_version="1.1.0"
                )
            metadata["checksums"] = {
                f: checksum(staging / f) for f in ("roads.parquet", "samples.parquet")
            }
            (staging / "network.json").write_text(
                json.dumps(dict(version=version, **metadata), indent=2)
            )
            staging.rename(target)
        else:
            network_manifest(target)
        current = Path(tmp) / "pointer"
        current.write_text(version)
        current.replace(root / "CURRENT")
    return target
