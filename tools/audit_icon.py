"""Compare loader inventories, then audit interval closure for two hours."""

import csv
import sys
from datetime import datetime
from pathlib import Path

from stradacast.grib import MEANS, MODELS, SUMS, Request, files, index, interval
from stradacast.ogd import checksum


def audit(root: Path, cycle: datetime, out: Path) -> None:
    with out.open("w") as stream, out.with_suffix(".sha256").open("w") as manifest:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "cycle model grid lead member cells min_p max_p p_tolerance negative_beyond positive_beyond max_abs_sw sw_tolerance sw_beyond snow_limit_missing".split()
        )
        for model in MODELS:
            r = Request(model, cycle, 2)
            assets = list(r.download(root))
            for path in sorted(assets):
                print(checksum(path), path.name, sep="  ", file=manifest)
            a = index(r, assets)
            b = index(r, files(root))
            if a != b:
                raise ValueError("Inventory differs")
            # Every key references exactly the same source, offset and normalization.
            print(model, len(a), flush=True)
            for h in (1, 2):
                beam_min, negative_beam = float("inf"), 0
                for member in r.members:

                    def closure(fields, a=a, h=h, member=member):
                        x, bound = interval(a, fields[0], h, member)
                        for f in fields[1:]:
                            y, e = interval(a, f, h, member)
                            x -= y
                            bound += e
                        return x, bound

                    p, eps = closure(SUMS)
                    sw, tol = closure(MEANS[:3])
                    beam, error = interval(a, "ASWDIR_S", h, member)
                    beam_min = min(beam_min, float(beam.min()))
                    negative_beam += int((beam < -error - 1e-8).sum())
                    writer.writerow(
                        [
                            cycle.isoformat(),
                            model,
                            a["CLAT", 0, 0].grid,
                            h,
                            member,
                            len(p),
                            p.min(),
                            p.max(),
                            eps,
                            (p < -eps).sum(),
                            (p > eps).sum(),
                            abs(sw).max(),
                            tol,
                            (abs(sw) > tol).sum(),
                            a["SNOWLMT", h, member].missing,
                        ]
                    )

                print(
                    model,
                    h,
                    "direct minimum",
                    beam_min,
                    "below tolerance",
                    negative_beam,
                    flush=True,
                )


if __name__ == "__main__":
    audit(Path(sys.argv[1]), datetime.fromisoformat(sys.argv[2]), Path(sys.argv[3]))
