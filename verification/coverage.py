"""Calendar support for one already selected verification cohort."""

from collections import Counter

import pandas as pd

KEY = ["site", "time"]
SEASONS = ("DJF", "MAM", "JJA", "SON")


def coverage(forecasts: pd.DataFrame, screened: pd.DataFrame | None = None) -> dict:
    """Count forecast keys once, even when observations are absent or duplicated.

    The blind inventory uses only the selected forecast table. With screening,
    count each matched or excluded forecast in its own UTC season. December
    belongs to the winter named after the following January.
    """
    f = forecasts[KEY].copy()
    if not isinstance(f.time.dtype, pd.DatetimeTZDtype) or f.isna().any().any():
        raise ValueError("Require identified sites and timezone-aware valid times")
    f["time"] = f.time.dt.tz_convert("UTC")
    if f.duplicated(KEY).any():
        raise ValueError("Ambiguous forecast mapping")
    if screened is not None:
        # The screening policy marks every copy of a repeated key as duplicate.
        # The first row therefore contributes only its shared rejection reason.
        lookup = screened[[*KEY, "reason", "treatment"]].drop_duplicates(KEY)
        f = f.merge(lookup, how="left", on=KEY, validate="one_to_one")
        f["reason"] = f.reason.fillna("no_observation")
    f["period"] = f.time.dt.tz_localize(None).dt.to_period("Q-NOV")
    f["hourly"] = f.time.eq(f.time.dt.floor("h"))
    periods = set(f.period)
    # A completely absent reserved season must remain visible in its own fold.
    if (
        "fold" in forecasts
        and forecasts.fold.isin(["period", "intersection"]).all()
        and len(f)
    ):
        for column, month in (("reserved_winter", 1), ("reserved_summer", 6)):
            periods.add(
                pd.Period(
                    year=int(forecasts[column].iloc[0]), month=month, freq="Q-NOV"
                )
            )
    rows = []
    totals = Counter()
    empty = f.iloc[:0]
    for site, part in f.groupby("site", observed=True):
        by_period = {key: value for key, value in part.groupby("period", observed=True)}
        for period in sorted(periods):
            block = by_period.get(period, empty)
            start, stop = period.start_time, (period + 1).start_time
            row = dict(
                site=str(site),
                season=SEASONS[period.quarter - 1],
                year=int(period.qyear),
                calendar_hours=int((stop - start) / pd.Timedelta(hours=1)),
                forecast_keys=len(block),
                forecast_hours=int(block.hourly.sum()),
            )
            if screened is not None:
                reasons = Counter(block.reason)
                totals.update(reasons)
                accepted = block[block.reason.eq("included")]
                row.update(
                    included=len(accepted),
                    included_hours=int(accepted.hourly.sum()),
                    no_observation=reasons["no_observation"],
                    rejected=len(block) - len(accepted) - reasons["no_observation"],
                    reasons=dict(sorted(reasons.items())),
                    treatment=dict(sorted(Counter(accepted.treatment).items())),
                )
            rows.append(row)
    result: dict = dict(forecast_keys=len(f), site_seasons=rows)
    if screened is not None:
        result.update(
            included=totals["included"],
            no_observation=totals["no_observation"],
            rejected=len(f) - totals["included"] - totals["no_observation"],
            reasons=dict(sorted(totals.items())),
        )
    return result
