"""Run from this directory after cargo build --release --locked."""

import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter as clock

started = clock()
import numpy as np


def engine(name):
    if name == "rust":
        import ctypes as ct

        ext = "dylib" if sys.platform == "darwin" else "so"
        run = ct.CDLL(f"./target/release/libstradacast_trial.{ext}").run
        arrays = np.ctypeslib.ndpointer(
            np.float64, ndim=2, flags="C_CONTIGUOUS,ALIGNED,WRITEABLE"
        )
        run.argtypes = [arrays, ct.c_size_t, arrays, ct.c_size_t]
        run.restype = None

        def advance(x, met):
            if x.shape[1] != 9 or met.shape[1] != 4 or np.shares_memory(x, met):
                raise ValueError("incompatible buffers")
            run(x, len(x), met, len(met))

        return advance
    from numba import njit, prange

    @njit(parallel=True)
    def step(x, met):
        for k in prange(len(x)):
            t, a, b, c, w, i, snow, q, m = x[k]
            for j in range(len(met)):
                air, sw, rain, solid = met[j]
                incoming = 60.0 * (
                    11.0 * (air - t) + sw * (0.4 if snow > 0.01 else 0.83) - 40.0
                )
                ab = 2400.0 * (a - t)
                bc = 1200.0 * (b - a)
                cd = 480.0 * (c - b)
                a += (bc - ab) / 120000.0
                b += (cd - bc) / 280000.0
                c -= cd / 720000.0
                q += incoming + rain * 334000.0
                m += rain + solid
                w += rain
                snow += solid
                h = t * 40000.0 + incoming + ab
                if h < 0 and w > 0:
                    frozen = min(w, -h / 334000.0)
                    w -= frozen
                    i += frozen
                    h += frozen * 334000.0
                elif h > 0 and snow + i > 0:
                    ds = min(snow, h / 334000.0)
                    snow -= ds
                    di = min(i, max(0.0, h / 334000.0 - ds))
                    i -= di
                    w += ds + di
                    h -= 334000.0 * (ds + di)
                t = h / 40000.0
            x[k, 0] = t
            x[k, 1] = a
            x[k, 2] = b
            x[k, 3] = c
            x[k, 4] = w
            x[k, 5] = i
            x[k, 6] = snow
            x[k, 7] = q
            x[k, 8] = m

    return step


def fixture():
    x = np.zeros((8192, 9))
    x[:, :4] = np.linspace(-8, 5, len(x))[:, None] * [1, 0.8, 0.6, 0.2]
    x[1::4, 4] = 0.4
    x[2::4, 5] = 0.3
    x[3::4, 6] = 2.0
    t = np.arange(720)
    sun = np.maximum(0, np.sin(np.pi * (t - 150) / 400))
    return x, np.column_stack(
        (
            -5.0 + 12.0 * sun,
            450.0 * sun,
            0.01 * ((t % 300) < 35),
            0.02 * ((t > 60) & (t < 100)),
        )
    )


def measure(name, path):
    run = engine(name)
    setup = clock() - started
    base, met = fixture()
    times = []
    for _ in range(8):
        x = base.copy()
        tic = clock()
        run(x, met)
        times.append(clock() - tic)
    y = base.copy()
    run(y, met[:317])
    run(y, met[317:])
    tic = clock()
    for _ in range(1000):
        run(y[:1], met[:0])
    overhead = (clock() - tic) * 1e3
    delta = x - base
    energy = abs(
        delta[:, :5] @ [40000.0, 120000.0, 280000.0, 720000.0, 334000.0] - x[:, 7]
    ).max()
    mass = abs(delta[:, 4:7].sum(axis=1) - x[:, 8]).max()
    split = abs(y - x).max()
    diff = abs(np.load(path) - x).max() if path.exists() else 0.0
    assert (
        energy < 1e-5
        and mass < 1e-10
        and max(split, diff) < 1e-8
        and x[:, 4:7].min() >= 0
    )
    if not path.exists():
        np.save(path, x)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        json.dumps(
            dict(
                engine=name,
                threads=int(os.environ["RAYON_NUM_THREADS"]),
                import_s=setup,
                cold_s=times[0],
                warm_s=times[1:],
                median_updates_s=len(x) * len(met) / np.median(times[1:]),
                empty_dispatch_us=overhead,
                rss_mib=rss / (1048576 if sys.platform == "darwin" else 1024),
                energy_max=energy,
                mass_max=mass,
                restart_max=split,
                reference_max=diff,
            )
        )
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        measure(sys.argv[1], Path(sys.argv[2]))
    else:
        data = []
        with tempfile.TemporaryDirectory() as temp:
            for threads in ("1", "4", "8"):
                for name in ("numba", "rust"):
                    row = json.loads(
                        subprocess.check_output(
                            [sys.executable, __file__, name, temp + "/ref.npy"],
                            env=dict(
                                os.environ,
                                NUMBA_NUM_THREADS=threads,
                                RAYON_NUM_THREADS=threads,
                            ),
                        )
                    )
                    data.append(row)
                    print(
                        name,
                        threads,
                        round(row["median_updates_s"]),
                        row["reference_max"],
                        flush=True,
                    )
        out = Path("results")
        out.mkdir(exist_ok=True)
        (out / "solver.json").write_text(
            json.dumps(
                dict(
                    os=platform.system(),
                    arch=platform.machine(),
                    python=platform.python_version(),
                    results=data,
                ),
                indent=2,
            )
            + "\n"
        )
