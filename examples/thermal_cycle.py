"""Idealized cold night, snowfall and warm day. Use only generated fluxes."""

import json
from datetime import UTC, datetime, timedelta

import geopandas as gp
import numpy as np
import xarray as xr

from stradacast.config import Action, Physics
from stradacast.downscaling import vapour_pressure
from stradacast.physics import ColumnModel, cold_start

START = datetime(2026, 1, 1, tzinfo=UTC)


def synthetic_cycle():
    points = gp.GeoDataFrame(
        dict(
            sample_id=["approach", "span"],
            structure=["open", "bridge"],
            category="8m Strasse",
        )
    )
    h = np.arange(37)
    f = xr.Dataset(
        coords=dict(sample=points.sample_id.to_numpy(), member=[0], hour=h),
        attrs={"cycle": START.isoformat()},
    )
    warm = h > 18
    air = np.where(warm, 10.0, -6.0)
    e = vapour_pressure(air)
    fields = dict(
        air_temperature=air,
        ground_temperature=1.0,
        specific_humidity=0.622 * e / (100000 - 0.378 * e),
        pressure=100000.0,
        wind_speed=3.0,
        rain=np.where(h == 1, 0.2, 0.0),
        solid=np.where((h > 6) & (h <= 10), 1.0, 0.0),
        wet_bulb=air,
        direct=np.where((h > 18) & (h <= 26), 450.0, 0.0),
        diffuse=np.where(warm, 50.0, 0.0),
        reflected=0.0,
        longwave=np.where(warm, 340.0, 250.0),
    )
    for field, values in fields.items():
        f[field] = (
            ("sample", "member", "hour"),
            np.broadcast_to(values, (2, 1, len(h))),
        )
    f["beam_factor"] = (("sample", "slot"), np.ones((2, 36 * 12)))
    return points, f


def run(material, scenario, seconds):
    points, f = synthetic_cycle()
    physics = Physics(
        material=material,
        step_seconds=seconds,
        actions=(
            Action(
                time=START + timedelta(hours=10), salt_g_m2=12, plough_fraction=0.75
            ),
        ),
    )
    initial = cold_start(f)
    initial[..., 4] = 0.25
    ds, state = ColumnModel(physics).simulate(f, points, scenario, initial, 10, 1)
    metrics = []
    for i in range(2):
        d = ds.isel(sample=i, member=0)

        def total(key, data=d):
            return float(data[key].sum())

        def first(test):
            idx = np.flatnonzero(test)
            return int((idx[0] + 1) * 10) if len(idx) else None

        profile = physics.deck if i else getattr(physics, material)
        capacity = np.multiply(profile.heat_capacity, profile.thickness_m)
        change = state[i, 0] - initial[i, 0]
        incoming = sum(
            total(key)
            for key in (
                "net_radiation",
                "sensible_heat",
                "latent_heat",
                "precipitation_heat",
                "traffic_heat",
                "deck_heat",
            )
        )
        energy = float(
            change[:4] @ capacity + 334000 * total("melt_net") - 600 * incoming
        )
        water = float(
            change[4:8].sum()
            - total("precipitation_input")
            - total("vapour_transfer")
            + total("ploughed")
            + total("solid_export")
            + total("spray")
            + total("runoff")
        )
        salt = float(change[8] - total("salt_added") + total("salt_removed"))
        assert abs(energy) < 0.001 and abs(water) < 1.0e-8 and abs(salt) < 1.0e-10
        assert (state[i, 0, 4:10] >= 0).all()
        if scenario == "natural":
            assert float(d.ice[:36].max()) > 0 and float(d.snow.max()) >= 1
            assert float(d.snow[107]) > 0 and float(d.snow[-1]) == 0
        metrics.append(
            dict(
                material="deck" if i else material,
                scenario=scenario,
                step_seconds=seconds,
                first_ice_min=first(d.ice.values >= 0.01),
                snow_clearance_min=first(
                    (np.arange(d.sizes["time"]) >= 108) & (d.snow.values < 0.1)
                ),
                min_pavement_C=float(d.pavement_temperature.min()),
                peak_snow_mm=float(d.snow.max()),
                ploughed_mm=total("ploughed"),
                salt_added_g_m2=total("salt_added") * 1000,
                final_salt_g_m2=float(state[i, 0, 8]) * 1000,
                energy_residual_J_m2=energy,
                water_residual_kg_m2=water,
                salt_residual_kg_m2=salt,
            )
        )
    return ds.surface_temperature.values[:, 0], metrics


def experiment():
    output = []
    for material, scenario in [
        ("asphalt", "natural"),
        ("heavy_asphalt", "natural"),
        ("concrete", "natural"),
        ("asphalt", "representative"),
        ("asphalt", "preventive_salting"),
        ("asphalt", "winter_maintenance"),
    ]:
        coarse, rows = run(material, scenario, 60)
        fine, reference = run(material, scenario, 15)
        for i in range(2 if material == "asphalt" else 1):
            output.append(
                dict(
                    coarse=rows[i],
                    fine=reference[i],
                    max_skin_difference_K=float(np.max(np.abs(coarse[i] - fine[i]))),
                )
            )
    return output


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2, allow_nan=False))
