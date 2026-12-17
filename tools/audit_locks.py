"""Check public registry coordinates only against OSV. No local package is sent."""

import json
import tomllib
from pathlib import Path
from urllib.request import Request, urlopen


def registry_packages():
    for lock, ecosystem, registry in [
        (
            "Cargo.lock",
            "crates.io",
            "registry+https://github.com/rust-lang/crates.io-index",
        ),
        (
            "benchmarks/prototype/Cargo.lock",
            "crates.io",
            "registry+https://github.com/rust-lang/crates.io-index",
        ),
        ("uv.lock", "PyPI", {"registry": "https://pypi.org/simple"}),
        (
            "benchmarks/prototype/uv.lock",
            "PyPI",
            {"registry": "https://pypi.org/simple"},
        ),
    ]:
        for dep in tomllib.loads(Path(lock).read_text())["package"]:
            if dep.get("source") == registry:
                yield ecosystem, dep["name"], dep["version"]
            elif dep.get("source") is not None and dep.get("source") not in (
                {"editable": "."},
                {"virtual": "."},
            ):
                raise ValueError("Unexpected registry. Review locally.")
    data = json.loads(Path("benchmarks/prototype/package-lock.json").read_text())
    for path, dep in data["packages"].items():
        if not path:
            continue
        if not dep["resolved"].startswith("https://registry.npmjs.org/"):
            raise ValueError("Unexpected npm source. Review locally.")
        yield "npm", path.split("node_modules/")[-1], dep["version"]


def main():
    packages = sorted(set(registry_packages()))
    body = json.dumps(
        dict(
            queries=[
                dict(package=dict(ecosystem=eco, name=name), version=version)
                for eco, name, version in packages
            ]
        )
    ).encode()
    request = Request(
        "https://api.osv.dev/v1/querybatch",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=60) as reply:
        results = json.load(reply)["results"]
    findings = []
    for package, result in zip(packages, results, strict=True):
        if result.get("next_page_token"):
            raise ValueError("Incomplete advisory response")
        for vuln in result.get("vulns", []):
            findings.append(dict(package=package, id=vuln["id"]))
    counts = {
        k: sum(p[0] == k for p in packages) for k in sorted({p[0] for p in packages})
    }
    print(json.dumps(dict(checked=counts, findings=findings), indent=2))
    if findings:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
