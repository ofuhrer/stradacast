"""Print one reproducible national trial configuration. No downloads or writes."""

import argparse
from datetime import date


def plan(model: str, exposure: str, day: date, seed: bool) -> str:
    """Use the 06 UTC cycle and a short restart from the preceding cycle."""
    duration, horizon, points, times = {
        "ch1": (3, 33, 16384, 6),
        "ch2": (6, 120, 8192, 24),
    }[model]
    tag = f"{exposure}-{model}"
    init = 6 - duration if seed else 6
    role = "seed" if seed else "run"
    restart = "" if seed else f'initialization="restart"\nrestart="data/{tag}-seed"'
    variables = 'variables=["state"]' if seed else ""
    return f"""cache="data/static"
[weather]
loader="directory"
path="data/{model}-{day:%Y%m%d}{init:02d}"
pattern="*.grib2"
[geography]
network="data/national-{exposure}"
exposure="{exposure}"
[physics]
mode="standard"
step_seconds=60
actions=[
 {{time={day}T09:00:00Z, salt_g_m2=10.0}},
 {{time={day}T16:00:00Z, plough_fraction=0.8}},
]
[execution]
scenarios=["natural","representative","preventive_salting","winter_maintenance"]
hours={duration if seed else horizon}
threads=64
memory_mib=98304
forcing_memory_mib=16384
{restart}
[output]
path="data/{tag}-{role}"
profile="full"
interval_minutes=60
products="members"
checkpoint=true
block_points={32768 if seed else points}
block_times={duration if seed else times}
{variables}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("ch1", "ch2"))
    parser.add_argument("exposure", choices=("open", "surface"))
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    print(plan(args.model, args.exposure, args.day, args.seed), end="")
