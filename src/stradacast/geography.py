"""Sample roads by true along-line distance in LV95. Preserve source Z for decks."""

import hashlib
import io
import json
import tempfile
from pathlib import Path

import geopandas as gp
import numpy as np
import pandas as pd
import pyogrio
import shapely as sh
from pyproj import Transformer
from scipy.spatial import KDTree

from . import swiss
from .config import Geography
from .grib import Key, Message

LV95 = 2056
TO_METRES = Transformer.from_crs(4326, 2056, always_xy=True)
TO_WGS = Transformer.from_crs(2056, 4326, always_xy=True)
CANTONS: tuple[str, ...] = tuple(
    "ZH BE LU UR SZ OW NW GL ZG FR SO BS BL SH AR AI SG GR AG TG TI VD VS NE GE JU".split()
)
STRUCTURES = {
    "Bruecke": "bridge",
    "Tunnel": "tunnel",
    "Galerie": "covered",
    "Bruecke mit Galerie": "covered",
    "Gedeckte Bruecke": "covered",
    "Unterfuehrung": "covered",
    "in/auf Gebaeude": "covered",
}
CATEGORIES = "3m Strasse|4m Strasse|6m Strasse|8m Strasse|10m Strasse|Autobahn|Autostrasse|Einfahrt|Ausfahrt|Zufahrt|Dienstzufahrt|Raststaette|Verbindung|Platz".split(
    "|"
)
COLS = ["UUID", "OBJEKTART", "KUNSTBAUTE", "BELAGSART", "BEFAHRBARK", "RICHTUNGSG"]


def _selection(cfg: Geography, cache: Path):
    regions = []
    if cfg.bbox:
        regions.append(
            sh.transform(sh.box(*cfg.bbox), TO_METRES.transform, interleaved=False)
        )
    if cfg.polygon:
        regions.append(gp.read_file(cfg.polygon).to_crs(LV95).geometry.union_all())
    if cfg.cantons or cfg.municipalities:
        units = pyogrio.read_dataframe(
            swiss.boundaries(cache),
            layer="tlm_hoheitsgebiet",
            columns=["bfs_nummer", "kantonsnummer", "icc"],
            force_2d=True,
        )
        if cfg.cantons:
            numbers = [CANTONS.index(c) + 1 for c in cfg.cantons if c != "LI"]
            units = units[
                units.kantonsnummer.isin(numbers)
                | ((units.icc == "LI") & ("LI" in cfg.cantons))
            ]
        if cfg.municipalities:
            units = units[units.bfs_nummer.isin(cfg.municipalities)]
        regions.append(units.geometry.union_all())
    return sh.intersection_all(regions) if regions else None


def compact_roads(cache: Path) -> Path:
    """Cache source labels, 3D centrelines and spatial bounds in bounded batches."""
    folder = cache / "swisstlm3d_2026-02"
    target = folder / "geoparquet-v1"
    if (target / "index.json").is_file():
        return target
    source = swiss.roads(cache)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staging = Path(tmp) / "parts"
        staging.mkdir()
        parts = []
        with pyogrio.open_arrow(
            source, columns=COLS, use_pyarrow=True, batch_size=32768
        ) as (_, batches):
            for number, batch in enumerate(batches):
                data = batch.select(COLS).to_pandas()
                geometry = sh.from_wkb(
                    batch["wkb_geometry"].to_numpy(zero_copy_only=False)
                )
                frame = gp.GeoDataFrame(data, geometry=geometry, crs=LV95)
                path = staging / f"{number:04}.parquet"
                frame.to_parquet(
                    path,
                    index=False,
                    schema_version="1.1.0",
                    compression="zstd",
                    write_covering_bbox=True,
                )
                parts.append(
                    dict(
                        path=path.name,
                        rows=len(frame),
                        sha256=swiss.checksum(path),
                        bbox=frame.total_bounds.tolist(),
                    )
                )
        (staging / "index.json").write_text(json.dumps(parts))
        staging.rename(target)
    return target


def eligible_roads(frame: gp.GeoDataFrame) -> pd.Series:
    """Apply the same pavement and drivability rules to all workloads."""
    eligible = frame.OBJEKTART.isin(CATEGORIES) | (
        (frame.OBJEKTART == "2m Weg") & (frame.BEFAHRBARK == "Wahr")
    )
    return eligible & (frame.BELAGSART == "Hart") & (frame.BEFAHRBARK != "Falsch")


def _partition(root: Path, item: dict, bounds) -> gp.GeoDataFrame:
    path = root / item["path"]
    if path.parent != root or swiss.checksum(path) != item["sha256"]:
        raise ValueError("Corrupt swissTLM3D partition. Rebuild the vector cache.")
    return gp.read_parquet(path, bbox=bounds)


def road_plan(cfg: Geography) -> pd.Series | None:
    """Read and authenticate the exact ID-to-spacing table before selecting roads."""
    if cfg.road_plan is None:
        return None
    payload = cfg.road_plan.read_bytes()
    if hashlib.sha256(payload).hexdigest() != cfg.road_plan_sha256:
        raise ValueError("Road plan checksum mismatch")
    frame = pd.read_parquet(io.BytesIO(payload))
    if (
        list(frame.columns) != ["UUID", "spacing"]
        or frame.empty
        or not pd.api.types.is_string_dtype(frame.UUID)
        or frame.UUID.isna().any()
        or not frame.UUID.is_unique
        or frame.UUID.str.strip().eq("").any()
        or not (
            pd.api.types.is_integer_dtype(frame.spacing)
            or pd.api.types.is_float_dtype(frame.spacing)
        )
        or frame.spacing.isna().any()
        or not frame.spacing.between(0, 1000, inclusive="right").all()
    ):
        raise ValueError(
            "Expected a nonempty road plan with unique UUID and spacing in (0, 1000] metres"
        )
    return frame.set_index("UUID").spacing


def _selection_with_tunnels(
    cfg: Geography, cache: Path
) -> tuple[gp.GeoDataFrame, np.ndarray]:
    plan = road_plan(cfg)
    area = _selection(cfg, cache)
    if area is not None and area.is_empty:
        raise ValueError("Empty selection")
    root = compact_roads(cache)

    partitions = json.loads((root / "index.json").read_text())
    # Include nearby portal endpoints even when just beyond the clipping boundary.
    bounds = (
        None if area is None else tuple(np.array(area.bounds) + [-0.1, -0.1, 0.1, 0.1])
    )
    frames = [
        _partition(root, item, bounds)
        for item in partitions
        if bounds is None or sh.box(*bounds).intersects(sh.box(*item["bbox"]))
    ]
    if not frames:
        raise ValueError("Selection outside national network")
    frame = gp.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=LV95)
    keep = eligible_roads(frame)
    # A category, ID or polygon filter must not hide the tunnel next door.
    tunnels = frame.geometry[keep & (frame.KUNSTBAUTE == "Tunnel")].to_numpy()
    if cfg.categories:
        keep &= frame.OBJEKTART.isin(cfg.categories)
    if cfg.road_ids:
        keep &= frame.UUID.isin(cfg.road_ids)
    if plan is not None:
        keep &= frame.UUID.isin(plan.index)
    frame = frame.loc[keep].copy()
    if plan is not None:
        if (
            len(frame) != len(plan)
            or not frame.UUID.is_unique
            or not (frame.length > 1.0e-6).all()
        ):
            raise ValueError("Missing, duplicate or ineligible UUID in road plan")
        frame["spacing_m"] = frame.UUID.map(plan).astype(float)
    frame["structure"] = frame.KUNSTBAUTE.map(STRUCTURES).fillna("open")
    frame = frame.rename(columns={"UUID": "road_id", "OBJEKTART": "category"})
    frame["offset_m"] = 0.0
    if area is not None:
        # Clip in 2D, then interpolate the interval on the original 3D line.
        source = frame.geometry.to_numpy()
        parts, owners = sh.get_parts(
            sh.intersection(sh.force_2d(source), sh.force_2d(area)), return_index=True
        )
        good = (sh.get_type_id(parts) == 1) & (sh.length(parts) > 1.0e-6)
        parts, owners = parts[good], owners[good]
        lines = source[owners]
        frame = frame.iloc[owners].copy().reset_index(drop=True)
        # At a closed line's seam both ends project to source distance
        # zero. An interior midpoint works in either clipping orientation.
        half = sh.length(parts) * 0.5
        midpoint = sh.line_interpolate_point(parts, half)
        offset = np.clip(
            sh.line_locate_point(lines, midpoint) - half,
            0,
            np.maximum(sh.length(lines) - 2 * half, 0),
        )
        frame["offset_m"] = offset
        frame["source_geometry"] = lines
        frame.geometry = parts
    return frame.loc[frame.length > 1.0e-6].reset_index(drop=True), tunnels


def select_roads(cfg: Geography, cache: Path) -> gp.GeoDataFrame:
    return _selection_with_tunnels(cfg, cache)[0]


def sample(
    roads: gp.GeoDataFrame,
    spacing: float | np.ndarray = 100.0,
    *,
    tunnels: np.ndarray | None = None,
) -> gp.GeoDataFrame:
    """Input features must already be split at changes in structure and have Z."""
    steps = np.broadcast_to(np.asarray(spacing, dtype=float), (len(roads),))
    if (
        not np.all(np.isfinite(steps) & (steps > 0))
        or roads.crs is None
        or roads.crs.to_epsg() != LV95
    ):
        raise ValueError("Require LV95 and positive spacing")
    lengths = roads.length.to_numpy()
    if not np.all(lengths > 0):
        raise ValueError("Zero length road")
    n = np.ceil(lengths / steps).astype(int)
    owner = np.repeat(np.arange(len(roads)), n)
    position = np.arange(len(owner)) - np.repeat(np.cumsum(n) - n, n)
    left = position * steps[owner]
    right = np.minimum(left + steps[owner], lengths[owner])
    rows = roads.iloc[owner]
    lines = rows[
        "source_geometry" if "source_geometry" in rows else "geometry"
    ].to_numpy()
    offset = rows["offset_m"].to_numpy() if "offset_m" in rows else 0.0
    centre = offset + (left + right) * 0.5
    points = sh.line_interpolate_point(lines, centre)
    p1 = sh.line_interpolate_point(lines, offset + left)
    p2 = sh.line_interpolate_point(lines, offset + right)
    bearing = (
        np.rad2deg(np.arctan2(sh.get_x(p2) - sh.get_x(p1), sh.get_y(p2) - sh.get_y(p1)))
        % 360
    )
    structure = rows.structure.to_numpy()
    portal = np.zeros(len(rows), dtype=bool)
    tube = (
        roads.geometry[roads.structure == "tunnel"].to_numpy()
        if tunnels is None
        else tunnels
    )
    if len(tube):
        ends = np.concatenate([sh.get_point(tube, 0), sh.get_point(tube, -1)])
        tree = KDTree(sh.get_coordinates(ends))
        portal = (structure != "tunnel") & (
            np.minimum(
                tree.query(sh.get_coordinates(p1))[0],
                tree.query(sh.get_coordinates(p2))[0],
            )
            < 0.1
        )
    ids = rows.road_id.to_numpy()
    return gp.GeoDataFrame(
        dict(
            sample_id=[f"{r}@{d:.6f}" for r, d in zip(ids, centre, strict=True)],
            road_id=ids,
            category=rows.category.to_numpy(),
            structure=structure,
            portal=portal,
            distance_m=centre,
            length_m=right - left,
            bearing=bearing,
            elevation=sh.get_z(points),
            geometry=sh.force_2d(points),
        ),
        crs=LV95,
    )


def prepare_samples(
    cfg: Geography, cache: Path
) -> tuple[gp.GeoDataFrame, gp.GeoDataFrame]:
    if cfg.points:
        area = _selection(cfg, cache)
        points = gp.GeoDataFrame(
            [p.model_dump() for p in cfg.points],
            geometry=gp.points_from_xy(
                [p.lon for p in cfg.points], [p.lat for p in cfg.points]
            ),
            crs=4326,
        ).to_crs(LV95)
        if area is not None:
            points = points.loc[points.intersects(area)].copy()
        points = points.rename(columns={"id": "sample_id"}).assign(
            category="point", road_id=None, portal=False, length_m=0.0, distance_m=0.0
        )
        points.bearing = points.bearing.astype(float)
        roads = gp.GeoDataFrame({"geometry": []}, crs=LV95)
    else:
        roads, tunnels = _selection_with_tunnels(cfg, cache)
        if cfg.road_plan is None:
            points = sample(roads, cfg.spacing_m, tunnels=tunnels)
        else:
            points = sample(roads, roads.spacing_m.to_numpy(), tunnels=tunnels)
        if "source_geometry" in roads:
            roads = roads.drop(columns="source_geometry")
    if cfg.elevation:
        points = points.loc[points.elevation.between(*cfg.elevation)].copy()
    if points.empty:
        raise ValueError("No eligible points within selection")
    if points.sample_id.duplicated().any() or not np.isfinite(points.elevation).all():
        raise ValueError("Nonunique or unlocated samples")
    points["supported"] = points.structure.isin(["open", "bridge"])
    points["lon"], points["lat"] = TO_WGS.transform(
        points.geometry.x.to_numpy(), points.geometry.y.to_numpy()
    )
    keys = ["lat", "lon", "sample_id"]
    if cfg.road_plan is not None:
        # History advances contiguous supported spans. Avoid fragmenting each
        # batch at every tunnel, while keeping the original order for old plans.
        keys.insert(0, "supported")
    return gp.GeoDataFrame(roads), gp.GeoDataFrame(
        points.sort_values(
            keys, ascending=[key != "supported" for key in keys]
        ).reset_index(drop=True)
    )


def grid_map(
    points: gp.GeoDataFrame, inventory: dict[Key, Message], cache: Path
) -> np.ndarray:
    """Closest land cell among eight neighbours, penalizing terrain mismatch."""
    constants = [inventory[k, 0, 0] for k in ("CLON", "CLAT", "HSURF", "FR_LAND")]
    digest = hashlib.sha256((constants[0].grid + "land-v1").encode())
    digest.update(points[["lon", "lat", "elevation"]].to_numpy(dtype="<f8").tobytes())
    for path in dict.fromkeys(c.path for c in constants):
        digest.update(swiss.checksum(path).encode())
    for c in constants:
        digest.update(c.offset.to_bytes(8, "little"))
    path = cache / f"mapping-{digest.hexdigest()}.npy"
    check = path.with_suffix(".sha256")
    if path.is_file() and check.is_file() and check.read_text() == swiss.checksum(path):
        saved = np.load(path, allow_pickle=False)
        if (
            saved.shape == (len(points),)
            and saved.dtype == np.int64
            and np.all((saved >= 0) & (saved < constants[0].cells))
        ):
            return saved
    lon, lat, height, land = [c.read() for c in constants]
    x, y = TO_METRES.transform(lon, lat)
    tree = KDTree(np.column_stack((x, y)))
    out = np.empty(len(points), dtype=np.int64)
    for start in range(0, len(points), 50000):
        section = points.iloc[start : start + 50000]
        dist, ix = tree.query(sh.get_coordinates(section.geometry), k=min(len(x), 8))
        if len(x) == 1:
            dist, ix = dist[:, None], ix[:, None]
        if np.max(dist[:, 0]) > 8000:
            raise ValueError("Point outside native grid")
        scores = (
            dist
            + 2 * np.abs(height[ix] - section.elevation.to_numpy()[:, None])
            + 4000 * (land[ix] < 0.5)
        )
        out[start : start + len(section)] = ix[
            np.arange(len(ix)), scores.argmin(axis=1)
        ]
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        stage = Path(tmp) / path.name
        np.save(stage, out, allow_pickle=False)
        marker = Path(tmp) / check.name
        marker.write_text(swiss.checksum(stage))
        stage.replace(path)
        marker.replace(check)
    return out
