"""Optional issue-time temperature information for Balanced v2.

No acquisition or station matching. The caller owns deployment metadata,
quality control, availability timestamps and the unassisted history.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self

import geopandas as gp
import numpy as np
import xarray as xr
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .config import ObservationOptions
from .ensemble import DESIGN, Balanced, BalancedV2
from .state import AnalysisState
from .storage import StorageError

DEPTHS = (0.0, 0.07, 0.30)


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", hide_input_in_errors=True
    )

    @field_validator("start", "end", "observed", "received", check_fields=False)
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class Installation(_Record):
    """Verified sensor deployment at one prepared sample over [start, end)."""

    sensor: str = Field(min_length=1)
    sample: str = Field(min_length=1)
    structure: Literal["open", "bridge"]
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.start >= self.end:
            raise ValueError("Invalid installation interval")
        return self


class Reading(_Record):
    """Temperature at depth in metres. Quality 4 denotes externally accepted."""

    sensor: str = Field(min_length=1)
    observed: AwareDatetime
    received: AwareDatetime
    depth: float
    degrees_c: float | None
    quality: int


class RoadObservations(_Record):
    """One immutable normalized packet. Supply tuples in Python, arrays in JSON."""

    schema_version: int = Field(ge=1, le=1)
    installations: tuple[Installation, ...]
    readings: tuple[Reading, ...]

    @classmethod
    def resolve(cls, options: ObservationOptions, packet: Self | None) -> Self:
        if options.path is None:
            if isinstance(packet, cls):
                return packet
            raise ValueError("Supply observations.path or a RoadObservations packet")
        if packet is not None:
            raise ValueError("Supply only one source of observations")
        try:
            return cls.model_validate_json(options.path.read_bytes())
        except (OSError, ValueError):
            raise ValueError(
                "Cannot read normalized road observation schema 1"
            ) from None


def _select(points, issue, packet):
    """Keep the newest unique as-of report per active deployment and depth."""
    active = {}
    occupied = set()
    # Check the entire reporting window. A sensor may have moved since a
    # reading was made, even if exactly one deployment is active at cutoff.
    sensor_end = {}
    sample_end = {}
    for site in sorted(packet.installations, key=lambda item: item.start):
        if site.start > issue or site.end <= issue - timedelta(hours=1):
            continue
        if (
            sensor_end.get(site.sensor, site.start) > site.start
            or sample_end.get(site.sample, site.start) > site.start
        ):
            raise ValueError("Ambiguous road installation in reporting window")
        sensor_end[site.sensor] = sample_end[site.sample] = site.end
        if issue < site.end:
            active[site.sensor] = site
            occupied.add(site.sample)
    # Only index deployed samples. Never build a network by station matrix.
    rows = {
        str(name): i for i, name in enumerate(points.sample_id) if str(name) in occupied
    }
    if len(rows) != len(occupied):
        raise ValueError("Unknown active road sample")
    for site in active.values():
        if points.structure.iloc[rows[site.sample]] != site.structure:
            raise ValueError("Installation structure differs from prepared sample")
    counts = Counter()
    unique = {}
    for r in packet.readings:
        site = active.get(r.sensor)
        if site is None or r.depth not in DEPTHS:
            counts["unknown_or_depth"] += 1
        elif not site.start <= r.observed <= r.received <= issue:
            counts["timing"] += 1
        elif issue - r.observed > timedelta(hours=1):
            counts["stale"] += 1
        else:
            tag = (site.sample, r.depth, r.observed)
            if tag in unique:
                counts["duplicate"] += 1 + int(unique[tag] is not None)
                unique[tag] = None
            else:
                unique[tag] = r
    latest = {}
    for (name, depth, observed), r in unique.items():
        if r is None:
            continue
        if r.quality != 4 or r.degrees_c is None or not -80 <= r.degrees_c <= 80:
            counts["quality_or_value"] += 1
            continue
        key = (rows[name], DEPTHS.index(depth))
        if key in latest:
            counts["superseded"] += 1
            if latest[key].observed > observed:
                continue
        latest[key] = r
    deployed = np.array(sorted(rows.values()), dtype=int)
    selected = np.array(
        [i for i in deployed if (i, 0) in latest and points.supported.iloc[i]],
        dtype=int,
    )
    values = np.full((len(selected), 3), np.nan)
    ages = np.full_like(values, np.nan)
    for k, i in enumerate(selected):
        for j in range(3):
            r = latest.get((i, j))
            if r is not None:
                values[k, j] = r.degrees_c
                ages[k, j] = (issue - r.observed).total_seconds() / 60
    return deployed, selected, values, ages, counts


def _properties(bridge):
    """Return cell centres and areal heat capacities for each draw."""
    bridge = np.asarray(bridge)
    if bridge.dtype.kind != "b" or bridge.ndim != 1:
        raise ValueError("Boolean deck mask required")
    dz = np.empty((len(bridge), len(DESIGN), 4))
    c = np.empty_like(dz)
    for j, draw in enumerate(DESIGN.values()):
        cfg = BalancedV2._model(draw).cfg
        for mask, p in [(bridge, cfg.deck), (~bridge, cfg.asphalt)]:
            dz[mask, j] = p.thickness_m
            c[mask, j] = p.heat_capacity
    return dz.cumsum(axis=2) - dz / 2, c * dz


def _innovation(prior, current, values, ages, z):
    """Time-align point readings to the simulated thermal profile at their own depths."""
    n = len(z)
    if (
        values.shape != ages.shape
        or values.shape != (n, 3)
        or prior.shape != current.shape
        or current.shape != (n, 16, 11)
    ):
        raise ValueError("Incorrect dimensions")
    valid = (
        np.isfinite(values)
        & np.isfinite(ages)
        & (ages >= 0)
        & (ages <= 60)
        & (abs(values) <= 80)
    )
    inc = np.full((n, 3), np.nan)
    for i in np.where(valid[:, 0])[0]:
        for j, d in enumerate(DEPTHS):
            if not valid[i, j] or d > z[i, :, -1].min():
                continue
            a = ages[i, j] / 60
            bg = prior[i, :, :4] * a + current[i, :, :4] * (1 - a)
            predicted = np.median(
                [np.interp(d, depth, t) for depth, t in zip(z[i], bg, strict=True)]
            )
            inc[i, j] = np.clip(values[i, j] - predicted, -8.0, 8.0) * np.exp(-a / 4)
    return inc


def _adjust(raw, inc, z, capacity):
    """Apply a temperature-only analysis increment. Account separately for heat input."""
    if (
        raw.shape != (*z.shape[:2], 11)
        or capacity.shape != z.shape
        or inc.shape != (len(z), 3)
    ):
        raise ValueError("Incorrect increment geometry")
    if (
        not np.isfinite(raw).all()
        or np.any(raw[..., 8] != 0)
        or (raw[..., 4:10] < 0).any()
    ):
        raise ValueError("Require a finite untreated state")
    new = raw.copy()
    for i in np.where(np.isfinite(inc[:, 0]))[0]:
        use = np.isfinite(inc[i])
        for j, centres in enumerate(z[i]):
            x = np.array([centres[0], 0.07, 0.30])[use]
            dv = np.interp(centres, x, inc[i, use]) * np.exp(
                -np.maximum(centres - x[-1], 0.0) / 0.10
            )
            t = new[i, j]
            t[:4] += dv
            if t[4] > 0:
                t[0] = max(t[0], 0.0)
            if t[5:8].sum() > 0:
                t[0] = min(t[0], 0.0)
            if t[7] == 0:
                t[10] = t[0]
    heat = ((new[:, :, :4] - raw[:, :, :4]) * capacity).sum(-1)
    return new, heat


@dataclass(frozen=True)
class Donors:
    lat: np.ndarray
    lon: np.ndarray
    bridge: np.ndarray
    residual: np.ndarray

    def interpolate(
        self, points: gp.GeoDataFrame, eligible: np.ndarray, radius: float
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Nearest three within radius. Bound scratch even for nationwide panels."""
        correction = np.zeros(len(points))
        nearest = np.full(len(points), np.nan)
        farthest = nearest.copy()
        count = np.zeros(len(points), dtype="u1")
        lat = points.lat.to_numpy()
        lon = points.lon.to_numpy()
        for bridge, structure in ((True, "bridge"), (False, "open")):
            sources = np.flatnonzero(self.bridge == bridge)
            targets = np.flatnonzero(
                eligible & points.structure.eq(structure).to_numpy()
            )
            for start in range(0, len(targets), 64):
                ix = targets[start : start + 64]
                dist = np.full((len(ix), 3), np.inf)
                best = np.zeros_like(dist, dtype=int)
                for offset in range(0, len(sources), 512):
                    ids = sources[offset : offset + 512]
                    dx = (lon[ix, None] - self.lon[ids]) * np.cos(
                        np.deg2rad((lat[ix, None] + self.lat[ids]) / 2)
                    )
                    d = 111.2 * np.hypot(lat[ix, None] - self.lat[ids], dx)
                    merged = np.column_stack((dist, d))
                    # Sources arrive in sample ID order. Stable ties across tiles.
                    order = np.argsort(merged, axis=1, kind="stable")[:, :3]
                    dist = np.take_along_axis(merged, order, axis=1)
                    best = np.take_along_axis(
                        np.column_stack((best, np.broadcast_to(ids, d.shape))),
                        order,
                        axis=1,
                    )
                count[ix] = (dist <= radius).sum(1)
                nearest[ix] = np.where(count[ix] > 0, dist[:, 0], np.nan)
                # A collocated target could be another ID for the same sensor.
                ok = (dist[:, 0] > 0) & (count[ix] == 3)
                if ok.any():
                    farthest[ix[ok]] = dist[ok, 2]
                    correction[ix[ok]] = np.average(
                        self.residual[best[ok]], axis=1, weights=1 / dist[ok] ** 2
                    )
        return correction, count, nearest, farthest


def _section(indices, start, size):
    left, right = np.searchsorted(indices, [start, start + size])
    part = slice(left, right)
    return indices[part] - start, part


@dataclass(frozen=True)
class ObservationPlan:
    """Store only deployed rows and a global donor panel across forecast sections."""

    issue: datetime
    deployed: np.ndarray
    selected: np.ndarray
    ages: np.ndarray
    updated: np.ndarray | None
    heat: np.ndarray
    donors: Donors | None
    metadata: dict

    @classmethod
    def prepare(
        cls,
        options: ObservationOptions,
        packet: RoadObservations | None,
        points: gp.GeoDataFrame,
        issue: datetime,
        driver: Balanced,
        current: np.ndarray,
        analysis: Path,
    ) -> Self:
        previous, before = AnalysisState(options.previous_analysis)._open(
            points, issue - timedelta(hours=1), driver.epoch
        )
        if type(before) is not BalancedV2 or type(driver) is not BalancedV2:
            raise StorageError("Observations require two Balanced v2 analyses")
        data = RoadObservations.resolve(options, packet)
        deployed, selected, values, ages, counts = _select(points, issue, data)
        sites = points.iloc[selected]
        bridge = sites.structure.eq("bridge").to_numpy(dtype=bool)
        z, capacity = _properties(bridge)
        raw = current[selected]
        inc = _innovation(previous[selected], raw, values, ages, z)
        if not np.isfinite(inc[:, 0]).all():
            raise StorageError("Invalid background for temperature update")
        ages[~np.isfinite(inc)] = np.nan
        updated = None
        heat = np.zeros(raw.shape[:2])
        if options.mode != "nearby":
            updated, heat = _adjust(raw, inc, z, capacity)
        donors = None
        if options.mode != "measured":
            order = np.argsort(sites.sample_id.astype(str).to_numpy())
            donors = Donors(
                sites.lat.to_numpy()[order],
                sites.lon.to_numpy()[order],
                bridge[order],
                inc[order, 0],
            )

        metadata = dict(
            schema=1,
            mode=options.mode,
            radius_km=options.radius_km,
            cutoff=issue.isoformat(),
            packet_sha256=sha256(data.model_dump_json().encode()).hexdigest(),
            previous_sha256=(options.previous_analysis / "SHA256").read_text(),
            analysis_sha256=(analysis / "SHA256").read_text(),
            active=len(deployed),
            eligible=len(selected),
            initialized=len(selected) if updated is not None else 0,
            rejected=dict(counts),
        )
        return cls(issue, deployed, selected, ages, updated, heat, donors, metadata)

    @property
    def resident_bytes(self) -> int:
        """Global sparse arrays kept alive during forecasting."""
        arrays = [self.deployed, self.selected, self.ages, self.heat]
        if self.updated is not None:
            arrays.append(self.updated)
        if self.donors is not None:
            arrays.extend(vars(self.donors).values())
        return sum(a.nbytes for a in arrays)

    def fork(self, start: int, background: np.ndarray) -> np.ndarray:
        if self.updated is not None:
            rows, part = _section(self.selected, start, len(background))
            if len(rows):
                background = background.copy()
                background[rows] = self.updated[part]
        return background

    def diagnostics(
        self, start: int, points: gp.GeoDataFrame, road: xr.Dataset
    ) -> xr.Dataset:
        n = len(points)
        rows, part = _section(self.selected, start, n)
        deployed = np.zeros(n, dtype=bool)
        deployed[_section(self.deployed, start, n)[0]] = True
        heat = np.zeros((n, len(DESIGN)))
        heat[rows] = self.heat[part]
        age = np.full((n, 3), np.nan)
        age[rows] = self.ages[part]
        ds = xr.Dataset(
            coords=dict(
                sample=road["sample"],
                depth_m=list(DEPTHS),
                physical=np.array(list(DESIGN), dtype=np.dtypes.StringDType()),
            ),
            attrs=dict(schema=1, mode=self.metadata["mode"]),
        )
        ds["deployed"] = ("sample", deployed)
        ds["initialized"] = (
            "sample",
            np.isfinite(age[:, 0]) & (self.updated is not None),
        )
        ds["age_minutes"] = (("sample", "depth_m"), age, {"units": "min"})
        ds["heat_j_m2"] = (("sample", "physical"), heat, {"units": "J m-2"})
        if self.donors is not None:
            supported = points.supported.to_numpy(dtype=bool)
            shift, count, near, far = self.donors.interpolate(
                points, supported & ~deployed, self.metadata["radius_km"]
            )
            hours = (
                road.time.values - np.datetime64(self.issue.replace(tzinfo=None), "ns")
            ) / np.timedelta64(1, "h")
            base = np.median(road.pavement_temperature.values, axis=1)
            base[~supported] = np.nan
            ds = ds.assign_coords(time=road.time)
            ds["donor_count"] = (
                "sample",
                count,
                {"long_name": "eligible donors, capped at three"},
            )
            ds["nearest_km"] = ("sample", near, {"units": "km"})
            ds["third_km"] = ("sample", far, {"units": "km"})
            ds["nearby_applied"] = (
                ("sample", "time"),
                np.isfinite(far[:, None]) & (hours <= 24),
            )
            ds["pavement_temperature_estimate"] = (
                ("sample", "time"),
                base + shift[:, None] * np.where(hours <= 24, np.exp(-hours / 4), 0),
                {
                    "units": "degC",
                    "long_name": "Pavement median with optional nearby temperature correction",
                },
            )
        return ds
