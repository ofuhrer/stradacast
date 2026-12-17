"""Regenerate the native dependency notices from the locked local crates."""

import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


def notices() -> str:
    data = json.loads(
        subprocess.check_output(
            ["cargo", "metadata", "--locked", "--offline", "--format-version", "1"]
        )
    )
    texts = defaultdict(list)
    for package in data["packages"]:
        if package["source"] is None:
            continue
        folder = Path(package["manifest_path"]).parent
        label = f"{package['name']} {package['version']} ({package['license']})"
        license_id = package["license"]
        if "MIT" in license_id and (folder / "LICENSE-MIT").exists():
            files = ["LICENSE-MIT"]
        elif license_id in {"BSD-2-Clause", "MIT", "Apache-2.0 WITH LLVM-exception"}:
            files = ["LICENSE"]
        else:
            raise ValueError(f"Review licence for {label}")
        if "Unicode-3.0" in license_id:
            files.append("LICENSE-UNICODE")
        for filename in files:
            texts[(folder / filename).read_text().strip()].append(label)
    header = """StradaCast native build dependencies
====================================

The list includes compile-time dependencies. Where a choice between MIT
and Apache-2.0 is available the MIT text is reproduced below. Independently
installed Python packages and external data retain their own terms.
"""
    groups = [
        "\n".join(sorted(packages)) + "\n\n" + license_text
        for license_text, packages in texts.items()
    ]
    return header + "\n" + "\n\n--------------------\n\n".join(sorted(groups)) + "\n"


if __name__ == "__main__":
    output = Path("THIRD_PARTY_NOTICES.txt")
    if "--check" in sys.argv:
        if output.read_text() != notices():
            raise SystemExit("Regenerate THIRD_PARTY_NOTICES.txt with tools/notices.py")
    else:
        output.write_text(notices())
