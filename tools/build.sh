#!/bin/sh
set -eu
# Keep developer and build directories out of compiler panic locations.
export RUSTFLAGS="${RUSTFLAGS:-} --remap-path-prefix=${HOME}=/build --remap-path-prefix=$(pwd)=/project"
if [ -n "${CARGO_HOME:-}" ]; then
    export RUSTFLAGS="$RUSTFLAGS --remap-path-prefix=$CARGO_HOME=/cargo"
fi
uv run --locked uv build --no-build-isolation --sdist
uv run --locked maturin build --release --locked --out dist
uv run --locked python tools/wheel_metadata.py dist/*.whl
uv run --locked python tools/check_artifacts.py dist/*.tar.gz dist/*.whl
