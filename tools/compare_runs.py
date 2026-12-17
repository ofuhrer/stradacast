"""Compare two CLI benchmark results with different layouts, offline."""

import json
import sys
from pathlib import Path

import numpy as np
import zarr

from stradacast.storage import Result


def compare(a: Path, b: Path):
    stats = [json.loads(f.read_text()) for f in (a, b)]
    results = [Result(Path(x["result"])) for x in stats]
    left, right = [result.metadata for result in results]
    for name in (
        "network_version",
        "model",
        "init_time",
        "input_assets",
        "restart_contract",
        "state_digest",
        "state_time",
    ):
        if left[name] != right[name]:
            raise ValueError(f"Mismatch in {name}")
    if set(left["groups"]) != set(right["groups"]):
        raise ValueError("Group mismatch")
    variables = 0
    adjustments = {}
    nbytes = 0
    for name in left["groups"]:
        groups = [zarr.open_group(str(r.path / name), mode="r") for r in results]
        if set(groups[0].array_keys()) != set(groups[1].array_keys()):
            raise ValueError("Array mismatch")
        for field in sorted(groups[0].array_keys()):
            x, y = [g[field] for g in groups]
            if (
                x.shape != y.shape
                or x.dtype != y.dtype
                or dict(x.attrs) != dict(y.attrs)
            ):
                raise ValueError(f"Mismatch in schema {name}/{field}")
            variables += 1
            if field in left["groups"][name]:
                nbytes += x.nbytes
            for start in range(0, x.shape[0], 4096):
                region = slice(start, start + 4096)
                v = x[region]
                np.testing.assert_array_equal(v, y[region], err_msg=f"{name}/{field}")
                if name == "weather/members" and field == "direct_adjustment":
                    adjustments["positive"] = adjustments.get("positive", 0) + int(
                        (v > 0).sum()
                    )
                    adjustments["max_w_m2"] = max(
                        adjustments.get("max_w_m2", 0), float(np.nanmax(v))
                    )
    measurements = []
    for record, meta in zip(stats, (left, right), strict=True):
        measurements.append(
            dict(
                **{
                    k: record[k]
                    for k in ("elapsed_s", "physical_bytes", "peak_rss_bytes")
                },
                threads=record.get("resources", record["settings"]["execution"])[
                    "threads"
                ],
                block_points=record.get("resources", record["settings"]["output"])[
                    "block_points"
                ],
                block_times=record["settings"]["output"]["block_times"],
                checksum_manifest=meta["checksums_digest"],
            )
        )
    return dict(
        model=left["model"],
        init_time=left["init_time"],
        end=left["state_time"],
        samples=left["samples"],
        masked=left["masked"],
        network=left["network_version"],
        members=len(left["expected_members"]),
        scenarios=left["config"]["execution"]["scenarios"],
        measurements=measurements,
        identical_arrays=variables,
        state_digest=left["state_digest"],
        data_bytes=nbytes,
        direct_adjustment=adjustments,
    )


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
