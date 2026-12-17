"""Build the comparator in a temporary project directory, separate from wheels."""

import math
import re
import subprocess
import sys
from pathlib import Path

source = Path(sys.argv[1]).resolve()
build = source / "build"
build.mkdir(exist_ok=True)
header = source / "examples/example1/src/InputParameters.h"
entries = re.findall(r"^\s*double (\w+)\s*=\s*([^;]+);", header.read_text(), re.M)
defaults = {
    name: float(value) if name != "Omega" else 2 * math.pi / 365
    for name, value in entries
}
defaults["TrfFricNgt"] = defaults["TrFfricDay"] = 0
expected = set(
    re.findall(
        r"REAL\(C_DOUBLE\)\s*::\s*(\w+)",
        (source / "src/InputParameters.f90.inc").read_text(),
        re.I,
    )
)
manual = "MinPrecmm MinWatmms MinSnowmms MaxWatmms WDampLim WWetLim WWearLim MinDepmms MinIcemms".split()
if set(defaults) != expected.difference(manual):
    raise ValueError(set(defaults) ^ expected.difference(manual))
(build / "defaults.inc").write_text(
    "".join(f"p%{k}={v:.17e}_c_double\n" for k, v in defaults.items())
)
names = "RoadSurfVariables RoadSurf BalanceModel BoundaryLayer Cond ConnectFortran2Carrays Coupling Initialization InputOutput ModRadiation Relaxation Storage SunPosition".split()
subprocess.run(
    [
        "gfortran",
        "-O2",
        "-ffree-line-length-none",
        "-cpp",
        "-I.",
        "-I../src",
        *[f"../src/{name}.f90" for name in names],
        "../examples/example1/src/Simulation.f90",
        str(Path(__file__).with_name("driver.f90").resolve()),
        "-o",
        "compare",
    ],
    cwd=build,
    check=True,
)
