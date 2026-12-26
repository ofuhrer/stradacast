"""Combine project-owned Python and native line counts."""

import json
import sys
from pathlib import Path

work = Path(sys.argv[1])
science = {
    "physics.py",
    "snow.py",
    "downscaling.py",
    "products.py",
    "forcing.py",
    "labelled.py",
    "subset.py",
    "exposure.py",
    "experimental.py",
    "_shade.py",
    "column.rs",
    "processes.rs",
    "lib.rs",
    "contact.rs",
    "depletion.rs",
    "snowcontact.rs",
    "melt.rs",
    "ensemble.py",
    "state.py",
    "observations.py",
    "evaluation.py",
}
data = {}
for name, v in json.loads((work / "python.json").read_text())["files"].items():
    detail = v["summary"]
    data[Path(name).name] = [detail["covered_lines"], detail["num_statements"]]
for record in json.loads((work / "native.json").read_text())["data"][0]["files"]:
    path = Path(record["filename"])
    if path.parent.name == "native":
        detail = record["summary"]["lines"]
        data[path.name] = [detail["covered"], detail["count"]]
if not science.issubset(data):
    raise ValueError(f"Coverage missing {science.difference(data)}")
report = {}
for kind, names in {
    "python": [k for k in data if k.endswith(".py")],
    "native": [k for k in data if k.endswith(".rs")],
    "science": science,
    "total": data,
}.items():
    covered, total = map(sum, zip(*(data[name] for name in names), strict=True))
    report[kind] = dict(
        covered=covered, total=total, percent=round(100 * covered / total, 2)
    )
print(json.dumps(report, indent=2))
(work / "summary.json").write_text(
    json.dumps(dict(groups=report, files=data), indent=2) + "\n"
)
if report["science"]["percent"] < 90 or report["total"]["percent"] < 80:
    raise SystemExit(1)
