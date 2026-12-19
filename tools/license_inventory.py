"""List licence declarations for locked packages. Run from the project root."""

import argparse
import hashlib
import json
import re
import subprocess
import tomllib
import zipfile
from email import message_from_bytes
from importlib.metadata import distributions
from pathlib import Path

from tools.audit_locks import registry_packages

PROTOTYPE = Path("benchmarks/prototype")
REPORT = Path("docs/evidence/dependencies.json")


def canonical(name):
    return re.sub(r"[-_.]+", "-", name.lower())


def declaration(metadata):
    expression = metadata.get("License-Expression")
    if expression:
        return expression
    labels = [
        value.split(" :: ")[-1]
        for value in metadata.get_all("Classifier", [])
        if value.startswith("License :: ") and not value.endswith("OSI Approved")
    ]
    return ", ".join(labels) or metadata.get("License", "").strip()


def python_licenses(wheels):
    result = {}
    for project in (Path("."), PROTOTYPE):
        paths = list(project.glob(".venv/lib/python*/site-packages"))
        for dist in distributions(path=paths):
            name = canonical(dist.name)
            label = declaration(dist.metadata)
            if not label and name in {"eccodeslib", "eckitlib"}:
                for path in dist.files or []:
                    if str(path).endswith(".dist-info/licenses/LICENSE"):
                        if re.match(
                            r"Apache License\s+Version 2\.0,", path.read_text().strip()
                        ):
                            label = "Apache-2.0 (wheel licence file)"
            if label:
                result[name, dist.version] = label

    # Platform and Python version markers leave some packages uninstalled.
    hashes = {
        wheel["hash"]
        for project in (Path("."), PROTOTYPE)
        for package in tomllib.loads((project / "uv.lock").read_text())["package"]
        for wheel in package.get("wheels", [])
    }
    for wheel in wheels.glob("*.whl"):
        if "sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest() not in hashes:
            raise ValueError(f"Unrecognized wheel {wheel.name}")
        with zipfile.ZipFile(wheel) as z:
            (path,) = [n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
            metadata = message_from_bytes(z.read(path))
            result[canonical(metadata["Name"]), metadata["Version"]] = declaration(
                metadata
            )
    return result


def inventory():
    packages = json.loads((PROTOTYPE / "package-lock.json").read_text())["packages"]
    npm = {
        (path.split("node_modules/")[-1], data["version"]): data["license"]
        for path, data in packages.items()
        if path
    }
    crates = {}
    for project in (Path("."), PROTOTYPE):
        data = subprocess.check_output(
            ["cargo", "metadata", "--locked", "--offline", "--format-version", "1"],
            cwd=project,
        )
        for package in json.loads(data)["packages"]:
            crates[package["name"], package["version"]] = package["license"]
    return {"npm": npm, "crates.io": crates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wheels", type=Path, help="Extra locked Python wheels to inspect"
    )
    args = parser.parse_args()
    keys = sorted(set(registry_packages()))
    if args.wheels is not None:
        declarations = inventory()
        declarations["PyPI"] = python_licenses(args.wheels)
        rows = []
        for eco, name, version in keys:
            label = declarations[eco].get((name, version))
            if not label or len(label) > 200 or "\n" in label:
                raise ValueError(f"Review declaration for {eco} {name} {version}")
            rows.append([eco, name, version, label])
        REPORT.write_text(
            "[\n" + ",\n".join("  " + json.dumps(row) for row in rows) + "\n]\n"
        )
    rows = json.loads(REPORT.read_text())
    if [(e, n, v) for e, n, v, _ in rows] != keys or not all(row[3] for row in rows):
        raise ValueError("Review licence declarations after lockfile changes")
    print(f"{len(rows)} locked versions have a recorded declaration")


if __name__ == "__main__":
    main()
