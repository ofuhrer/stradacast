"""Attribute bytes of an existing forecast without reading or rewriting its arrays."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from stradacast.config import ROAD_EXPORT
from stradacast.storage import Result, current


def _raise(error: OSError) -> None:
    raise error


def measure(path: Path) -> dict:
    """Group file lengths and allocated blocks. Exclude directories and input caches."""
    root = current(path) if (path / "CURRENT").is_file() else path
    meta = Result(root).metadata
    groups = meta["groups"]
    lengths: Counter[str] = Counter()
    blocks: Counter[str] = Counter()
    counts: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    for directory, _, files in os.walk(root, onerror=_raise):
        folder = Path(directory)
        parts = folder.relative_to(root).parts
        group = "/".join(parts[:1] if parts[:1] == ("quality",) else parts[:2])
        field = parts[len(group.split("/")) :][:1]
        for filename in files:
            stat = (folder / filename).stat()
            if not parts:
                category = "checkpoint" if filename == "state.npy" else "provenance"
            elif group == "quality":
                category = "quality"
            elif group == "weather/members":
                category = "weather"
            elif group.endswith("/members") and group in groups:
                category = (
                    "other_road"
                    if field
                    and field[0] in groups[group]
                    and field[0] not in ROAD_EXPORT
                    else "road"
                )
            elif group in groups:
                category = "summaries_and_events"
            else:
                category = "group_metadata"
            if field and field[0] in groups.get(group, {}):
                fields[group + "/" + field[0]] += stat.st_size
            lengths[category] += stat.st_size
            blocks[category] += 512 * stat.st_blocks
            counts[category] += 1
    return dict(
        network=meta["network_version"],
        model=meta["model"],
        cycle=meta["init_time"],
        samples=meta["samples"],
        exported_members=meta["exported_members"],
        native_selection=meta["native_selection"],
        input_asset_bytes=sum(item["bytes"] for item in meta["input_assets"]),
        file_count=counts.total(),
        file_bytes=lengths.total(),
        allocated_bytes=blocks.total(),
        file_bytes_by_category=dict(lengths),
        allocated_bytes_by_category=dict(blocks),
        files_by_category=dict(counts),
        file_bytes_by_field=dict(fields),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "forecast", type=Path, help="Run directory or its parent with CURRENT"
    )
    print(json.dumps(measure(parser.parse_args().forecast), indent=2, sort_keys=True))
