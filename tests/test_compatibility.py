"""Reject unsupported versions before interpreting forecast or checkpoint values."""

import json
from datetime import UTC, datetime

import pytest

from stradacast.cli import _diagnostic
from stradacast.config import Config
from stradacast.execution import _restart
from stradacast.exposure import network_manifest
from stradacast.storage import VERSIONS, Result, StorageError


@pytest.mark.parametrize("value", [True, 1.0, "1", 2])
def test_plan_version(tmp_path, value):
    with pytest.raises(ValueError, match="configuration version 1"):
        Config.model_validate({"schema_version": value})
    (tmp_path / "base.toml").write_text(f"schema_version = {json.dumps(value)}")
    plan = tmp_path / "plan.toml"
    plan.write_text('include = ["base.toml"]\nschema_version = 1')
    with pytest.raises(ValueError, match="configuration version 1"):
        Config.load(plan)
    (tmp_path / "network.json").write_text(json.dumps({"schema": value}))
    with pytest.raises(ValueError, match="Run prepare"):
        network_manifest(tmp_path)


@pytest.mark.parametrize(
    "field", ["forecast", "schema", "classification", "state", "parameters"]
)
def test_manifest_version(tmp_path, field):
    path = tmp_path / "manifest.json"
    for value in (True, float(VERSIONS[field]), 99, "private-text", None):
        path.write_text(
            json.dumps(
                dict(complete=True, versions={**VERSIONS, field: value}, groups={})
            )
        )
        result = Result(tmp_path)
        restart = field in ("state", "parameters")
        if restart:
            assert result.metadata["complete"]
        with pytest.raises(StorageError, match=f"Unsupported {field} version") as exc:
            if restart:
                config = Config.load(
                    "examples/offline.toml",
                    execution=dict(initialization="restart", restart=tmp_path),
                )
                _restart(config, {}, datetime(2026, 1, 1, tzinfo=UTC))
            else:
                result.open("natural/members")
        error = _diagnostic(exc.value, "forecast" if restart else "inspect")
        assert "private-text" not in error["message"]
        assert error["inputs"] == ["execution.restart" if restart else "output.path"]


def test_broken_manifest(tmp_path):
    path = tmp_path / "manifest.json"
    for text in [
        None,
        "{",
        "[]",
        '{"complete": 1}',
        '{"complete": true, "versions":[]}',
        json.dumps(dict(complete=True, versions=VERSIONS, groups=[])),
    ]:
        if text is not None:
            path.write_text(text)
        with pytest.raises(StorageError, match="rerun"):
            Result(tmp_path).open("natural/members")


def test_public_deprecation_notice():
    from stradacast._compat import warn_deprecated

    def old_client():
        warn_deprecated("old_client", "new_client()", since=(1, 4), removal_major=2)

    with pytest.warns(
        DeprecationWarning, match=r"old_client.*1\.4.*new_client\(\).*2\.0.*one minor"
    ) as notices:
        old_client()
    assert notices[0].filename == __file__
    with pytest.raises(ValueError, match="later major"):
        warn_deprecated("old_client", "new_client()", since=(1, 4), removal_major=1)
