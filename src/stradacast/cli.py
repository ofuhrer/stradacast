"""One-shot command line interface. All timestamps include an explicit UTC offset."""

import argparse
import errno
import json
import logging
import re
import resource
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import NoReturn

from pydantic import ValidationError

from . import __version__
from .example import demo
from .execution import Forecast
from .grib import InputError
from .ogd import AcquisitionError
from .physics import SimulationError
from .storage import Result, StorageError

_SENSITIVE = re.compile(
    r"://|[?&]|signature|authorization|bearer|password|api[_-]?key|token|secret",
    re.IGNORECASE,
)


def _safe(message: str) -> str:
    if _SENSITIVE.search(message):
        return "Sensitive details omitted. Check the configured input and access."
    return message[:1200]


def _diagnostic(exc: Exception, stage: str) -> dict:
    """Provide stable routing fields without echoing untrusted arguments."""
    category = "internal"
    inputs = ["request"]
    remedy = "Check the installed version and repeat with a minimal configuration."
    message = "Processing failed."
    for error, label, settings, suggestion in (
        (
            InputError,
            "inputs",
            ["weather", "model", "init_time"],
            "Check model, cycle, members, lead range and required GRIB messages. Run validate.",
        ),
        (
            AcquisitionError,
            "acquisition",
            ["weather", "cache"],
            "Check source access and availability of the exact requested assets.",
        ),
        (
            StorageError,
            "storage",
            ["output.path"],
            "Check the output volume, available space and compatibility of saved versions.",
        ),
        (
            SimulationError,
            "simulation",
            ["physics"],
            "Check the material, time step, initial state and meteorological bounds.",
        ),
        (
            ValueError,
            "configuration",
            ["config"],
            "Correct the configuration and CLI overrides, then rerun validate.",
        ),
        (
            OSError,
            "filesystem",
            ["config", "geography.network", "weather.path", "output.path"],
            "Check local paths, permissions and available disk space.",
        ),
    ):
        if isinstance(exc, error):
            category, inputs, remedy = label, settings, suggestion
            message = _safe(str(exc))
            break
    if isinstance(exc, ValidationError):
        errors = exc.errors(
            include_input=False, include_url=False, include_context=False
        )
        inputs = sorted(
            {_safe(".".join(map(str, e["loc"])) or "config") for e in errors}
        )
        message = _safe(" | ".join(e["msg"] for e in errors))
    elif isinstance(exc, StorageError):
        if "analysis checkpoint" in message.lower():
            inputs = ["execution.analysis"]
            remedy = "Select an intact analysis for this issue, road network and physical design."
        elif "restart" in message.lower():
            inputs = ["execution.restart"]
            remedy = "Select a checkpoint matching the network, model, cycle, member order, scenarios and parameters."
        elif "network" in message.lower():
            inputs = ["geography.network"]
            remedy = "Run prepare for the requested geography and retry."
    elif isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC:
            category = "storage"
            remedy = (
                "Free space on the affected volume or select a larger local volume."
            )
        message = exc.strerror or "Local file operation failed."
        if (
            isinstance(exc, FileNotFoundError)
            and exc.filename
            and Path(exc.filename).name == "CURRENT"
        ):
            inputs = ["output.path" if stage == "inspect" else "geography.network"]
            remedy = (
                "Select a completed run."
                if stage == "inspect"
                else "Run prepare with the same configuration before forecasting."
            )
    return dict(
        stage=stage,
        category=category,
        inputs=inputs,
        message=_safe(message),
        remedy=remedy,
    )


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Argparse normally prints the full invalid value, including signed URLs.
        options = sorted(
            set(re.findall(r"--[a-z]+(?:-[a-z]+)*", message))
            & set(self._option_string_actions)
        )
        report = dict(
            stage="arguments",
            category="configuration",
            inputs=options or ["command"],
            message="Missing or invalid command-line arguments.",
            remedy=f"Run {self.prog} --help for accepted options and value types.",
        )
        self.exit(2, json.dumps(report) + "\n")


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            dict(level=record.levelname, message=_safe(record.getMessage()))
        )


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(
        prog="stradacast", description="Experimental ensemble road weather forecasts"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="stage", required=True)
    commands.add_parser("demo", help="Run the installed offline example").add_argument(
        "root", type=Path
    )
    for name in (
        "plan",
        "prepare",
        "download",
        "validate",
        "forecast",
        "inspect",
        "benchmark",
    ):
        cmd = commands.add_parser(name)
        cmd.add_argument("--config", type=Path, required=True)
        if name == "inspect":
            cmd.add_argument(
                "--verify",
                action="store_true",
                help="Check the full forecast against its checksum list before returning the manifest",
            )
        if name == "benchmark":
            cmd.add_argument(
                "--compute-only",
                action="store_true",
                help="Hash fields without writing forecasts or checkpoints",
            )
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
    logger = logging.getLogger("stradacast")
    previous = logger.handlers[:], logger.level, logger.propagate
    try:
        if args.stage == "demo":
            print(json.dumps(demo(args.root)))
            return 0
        overrides = {
            k: v
            for k, v in vars(args).items()
            if k in ("hours", "control", "threads") and v is not None
        }
        fc = Forecast.from_config(args.config, execution=overrides)
        logger.propagate = False
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_Formatter())
        logger.handlers[:] = [handler]
        logger.setLevel(fc.config.execution.log_level)
        if args.stage == "prepare":
            data = {"network": str(fc.prepare())}
        elif args.stage == "inspect":
            published = Result.latest(fc.config.output.path)
            data = published.verify() if args.verify else published.metadata
        elif args.stage == "plan":
            data = fc.plan(args.model, args.init_time)
        elif args.stage == "validate":
            data = fc.validate(args.model, args.init_time)
        elif args.stage == "download":
            data = fc.download(args.model, args.init_time)
        elif args.stage == "benchmark" and args.compute_only:
            data = fc.benchmark_compute(args.model, args.init_time)
            data.update(
                elapsed_s=perf_counter() - start,
                peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                * (1 if sys.platform == "darwin" else 1024),
            )
        else:
            result = fc.run(args.model, args.init_time)
            elapsed = perf_counter() - start
            data = {"result": str(result.path), "elapsed_s": elapsed}
            if args.stage == "benchmark":
                if "observations" in result.metadata:
                    data["observations"] = result.metadata["observations"]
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
                    native_selection=result.metadata["native_selection"],
                    samples=result.metadata["samples"],
                    settings=result.metadata["config"],
                )
        print(json.dumps(data))
        return 0
    except Exception as exc:
        print(json.dumps(_diagnostic(exc, args.stage)), file=sys.stderr)
        return 1
    finally:
        handlers, level, propagate = previous
        logger.handlers[:] = handlers
        logger.setLevel(level)
        logger.propagate = propagate


if __name__ == "__main__":
    raise SystemExit(main())
