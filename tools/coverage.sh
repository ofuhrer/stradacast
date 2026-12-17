#!/bin/sh
# Exercise the exact native extension via the Python tests without replacing the installed library.
set -eu
base="$(pwd)"
work="$base/.work/coverage"
mkdir -p "$work/stradacast"
python="$base/.venv/bin/python"
host="$(rustc -vV | sed -n 's/^host: //p')"
llvm="$(rustc --print sysroot)/lib/rustlib/$host/bin"
test -x "$llvm/llvm-cov" || { echo "Install rustup component llvm-tools-preview" >&2; exit 2; }
export PYO3_PYTHON="$python"
cargo rustc --locked --lib -- -C instrument-coverage
case "$(uname)" in
Darwin) extension=target/debug/lib_core.dylib;;
Linux) extension=target/debug/lib_core.so;;
esac
cp "$extension" "$work/stradacast/_core.so"
cp src/stradacast/*.py "$work/stradacast/"
profiles="$(mktemp -d "$work/profiles-XXXXXX")"
export LLVM_PROFILE_FILE="$profiles/%m-%p.profraw"
export PYTHONPATH="$work"
"$python" -m pytest --cov=stradacast --cov-report="json:$work/python.json" -q
"$llvm/llvm-profdata" merge -sparse "$profiles"/*.profraw -o "$work/native.profdata"
"$llvm/llvm-cov" export "$work/stradacast/_core.so" -instr-profile="$work/native.profdata" -summary-only -ignore-filename-regex='/.cargo/|/rustc/|/rustlib/' > "$work/native.json"
"$python" tools/coverage_report.py "$work"
