"""Reviewed road-sensor mappings for offline replay only."""

import pandas as pd

PERIOD = ("installation_id", "valid_from", "valid_until")
IDENTITY = ("site", "lineage", "sample_id")


def in_service(frame: pd.DataFrame, times: pd.Series) -> pd.Series:
    """A timestamp on a replacement boundary belongs to the later deployment."""
    return times.ge(frame.valid_from) & times.lt(frame.valid_until)


def reviewed_register(register: pd.DataFrame, network: str) -> pd.DataFrame:
    """Validate the whole register before selecting valid forecast instants."""
    data = register.copy()
    required = [*IDENTITY, "network_version", "reviewed"]
    if (
        data.empty
        or not set(required).issubset(data)
        or data[required].isna().any().any()
        or not pd.api.types.is_bool_dtype(data.reviewed)
        or not data.reviewed.all()
        or not data.network_version.eq(network).all()
    ):
        raise ValueError(
            "Require unique reviewed site, lineage and sample on this network"
        )
    if "validation_authorized" in data and (
        not pd.api.types.is_bool_dtype(data.validation_authorized)
        or not data.validation_authorized.fillna(False).all()
    ):
        raise ValueError("Missing validation authorization")
    if {"valid_from_utc", "valid_until_utc"}.intersection(data.columns):
        raise ValueError("Use valid_from and valid_until for installation bounds")
    dated = not set(PERIOD).isdisjoint(data.columns)
    if dated and (
        not set(PERIOD).issubset(data) or data[list(PERIOD)].isna().any().any()
    ):
        raise ValueError("Require complete installation_id, valid_from and valid_until")
    for key in [*IDENTITY, *(["installation_id"] if dated else [])]:
        if (
            not data[key]
            .map(lambda value: isinstance(value, str) and bool(value.strip()))
            .all()
        ):
            raise ValueError(f"Require a nonempty string for {key}")
    if not dated:
        if any(data[k].duplicated().any() for k in IDENTITY):
            raise ValueError(
                "Require unique reviewed site, lineage and sample on this network"
            )
        return data

    for key in ("valid_from", "valid_until"):
        if not isinstance(data[key].dtype, pd.DatetimeTZDtype):
            raise ValueError("Require timezone-aware installation bounds")
        data[key] = data[key].dt.tz_convert("UTC")
    if not data.valid_from.lt(data.valid_until).all():
        raise ValueError("Empty or reversed installation period")
    if data.groupby("site").lineage.nunique().gt(1).any():
        raise ValueError("A site must retain its holdout lineage")
    if data.duplicated(["site", "installation_id"]).any():
        raise ValueError("Use a distinct installation_id for each deployment at a site")
    ordered = data.sort_values("valid_from")
    for key in IDENTITY:
        previous_end = ordered.groupby(key).valid_until.shift()
        if ordered.valid_from.lt(previous_end).any():
            raise ValueError(f"Overlapping installation periods for {key}")
    return data


def deployment_keys(forecasts: pd.DataFrame, other: pd.DataFrame) -> list[str]:
    """Never silently pair a dated installation with an unidentified table."""
    if "installation_id" not in forecasts and "installation_id" not in other:
        return []
    for source in (forecasts, other):
        if not {"installation_id", "lineage"}.issubset(source):
            raise ValueError("Require installation_id and lineage in both tables")
    return ["installation_id"]
