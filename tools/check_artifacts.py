"""Fail closed on unexpected distribution paths and local material."""

import hashlib
import re
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath


def inspect(path: Path) -> None:
    sdist = path.name.endswith(".tar.gz")
    if sdist:
        with tarfile.open(path) as source:
            files = {
                item.name.split("/", 1)[1]: source.extractfile(item).read()
                for item in source.getmembers()
                if item.isfile()
            }
    else:
        with zipfile.ZipFile(path) as wheel:
            files = {
                name: wheel.read(name)
                for name in wheel.namelist()
                if not name.endswith("/")
            }
    for name, content in files.items():
        p = PurePosixPath(name)
        allowed = (
            {
                "Cargo.toml",
                "Cargo.lock",
                "LICENSE",
                "pyproject.toml",
                "README.md",
                "THIRD_PARTY_NOTICES.txt",
                "PKG-INFO",
                "native",
                "src",
            }
            if sdist
            else {"stradacast", path.name.split("-cp")[0] + ".dist-info"}
        )
        if (
            p.is_absolute()
            or ".." in p.parts
            or p.parts[0] not in allowed
            or "__pycache__" in p.parts
            or p.suffix
            in (".pyc", ".grib", ".grib2", ".npy", ".npz", ".parquet", ".csv")
        ):
            raise ValueError(f"Unexpected artifact entry {name}")
        if re.search(
            rb"(/Users/|/scratch/mch/|/home/|/root/|X-Amz-Signature=|AWSAccessKeyId=|-----BEGIN .*PRIVATE KEY)",
            content,
        ):
            raise ValueError(f"Local or sensitive material in {name}")
    if not any(k.endswith("THIRD_PARTY_NOTICES.txt") for k in files):
        raise ValueError("Native dependency notices missing")
    if not any(k.endswith("LICENSE") for k in files):
        raise ValueError("License missing")
    if not any(k.endswith("stradacast/__init__.py") for k in files):
        raise ValueError("Package missing")
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)


if __name__ == "__main__":
    for file in sys.argv[1:]:
        inspect(Path(file))
