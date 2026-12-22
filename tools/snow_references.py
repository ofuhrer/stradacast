"""Build offline snow-step controls in an isolated copy of the native source."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".work/snow-controls"
LIMITS = (1, 2, 5, 10, 15, 30, 60)


def build():
    if sys.platform not in ("darwin", "linux"):
        raise RuntimeError("Use a Mac or Linux host")
    work = OUT / "source"
    work.mkdir(parents=True, exist_ok=True)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(ROOT / name, work / name)
    shutil.copytree(ROOT / "native", work / "native", dirs_exist_ok=True)
    file = work / "native/column.rs"
    original = file.read_text()
    needle = "left.min(5)"
    if original.count(needle) != 1:
        raise ValueError("Review the snow-step rule before constructing controls")
    for limit in LIMITS:
        file.write_text(original.replace(needle, f"left.min({limit})"))
        subprocess.run(
            ["cargo", "build", "--release", "--locked", "--lib"],
            cwd=work,
            env={
                **os.environ,
                "CARGO_TARGET_DIR": str(work / "target"),
                "PYO3_PYTHON": sys.executable,
            },
            check=True,
        )
        folder = OUT / str(limit)
        folder.mkdir(exist_ok=True)
        ext = "dylib" if sys.platform == "darwin" else "so"
        dest = folder / "_core.abi3.so"
        tmp = dest.with_suffix(".tmp")
        shutil.copyfile(work / f"target/release/lib_core.{ext}", tmp)
        tmp.replace(dest)


if __name__ == "__main__":
    build()
