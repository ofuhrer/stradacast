"""One-shot command line interface. All timestamps include an explicit UTC offset."""

import argparse
import json
import logging
import resource
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

from .execution import Forecast
from .grib import InputError
from .ogd import AcquisitionError
from .physics import SimulationError
from .storage import Result, StorageError, current


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(dict(level=record.levelname, message=record.getMessage()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="stradacast", description="Experimental ensemble road weather forecasts"
    )
    commands = parser.add_subparsers(dest="stage", required=True)
    for name in ("prepare", "download", "validate", "forecast", "inspect", "benchmark"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--config", type=Path, required=True)
        if name not in ("prepare", "inspect"):
            cmd.add_argument("--model", required=True)
            cmd.add_argument("--init-time", type=datetime.fromisoformat, required=True)
            cmd.add_argument("--hours", type=int)
            cmd.add_argument(
                "--control", action=argparse.BooleanOptionalAction, default=None
            )
            cmd.add_argument("--threads", type=int)
    args = parser.parse_args(argv)
    start = perf_counter()
    try:
        overrides = {
            k: v
            for k, v in vars(args).items()
            if k in ("hours", "control", "threads") and v is not None
        }
        fc = Forecast.from_config(args.config, execution=overrides)
        logger = logging.getLogger("stradacast")
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_Formatter())
        logger.handlers[:] = [handler]
        logger.setLevel(fc.config.execution.log_level)
        if args.stage == "prepare":
            data = {"network": str(fc.prepare())}
        elif args.stage == "inspect":
            data = Result(current(fc.config.output.path)).metadata
        elif args.stage == "validate":
            data = fc.validate(args.model, args.init_time)
        elif args.stage == "download":
            data = fc.download(args.model, args.init_time)
        else:
            result = fc.run(args.model, args.init_time)
            elapsed = perf_counter() - start
            data = {"result": str(result.path), "elapsed_s": elapsed}
            if args.stage == "benchmark":
                data.update(
                    peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                    * (1 if sys.platform == "darwin" else 1024),
                    physical_bytes=sum(
                        p.stat().st_blocks * 512
                        for p in result.path.rglob("*")
                        if p.is_file()
                    ),
                    resources=result.metadata["resources"],
                    stage_seconds=result.metadata["stage_seconds"],
                    validation_seconds=result.metadata["validation_seconds"],
                    inputs=result.metadata["input_assets"],
                    samples=result.metadata["samples"],
                    settings=result.metadata["config"],
                )
        print(json.dumps(data))
        return 0
    except Exception as exc:
        category = "internal"
        message = "Processing failed. Inspect the inputs using the Python API."
        for error, label in [
            (InputError, "inputs"),
            (AcquisitionError, "acquisition"),
            (StorageError, "storage"),
            (SimulationError, "simulation"),
            (ValueError, "configuration"),
            (OSError, "filesystem"),
        ]:
            if isinstance(exc, error):
                category = label
                message = str(exc)
                break
        if isinstance(exc, ValidationError):
            message = str(
                exc.errors(
                    include_input=False, include_url=False, include_context=False
                )
            )
        if "://" in message:
            message = "Request failed. Check the configured source and access."
        print(
            json.dumps(dict(stage=args.stage, category=category, message=message)),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
