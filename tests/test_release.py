"""Versioned public client, publication pinning and optional payload checks."""

import json
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

from stradacast import Result, StorageError, __version__, _core
from stradacast.cli import main
from stradacast.ogd import checksum
from stradacast.storage import VERSIONS


def test_release_versions(capsys):
    assert __version__ == version("stradacast") == _core.PACKAGE_VERSION
    for file, key in [("pyproject.toml", "project"), ("Cargo.toml", "package")]:
        assert (
            tomllib.loads(Path(file).read_text())[key]["version"].replace(
                "-dev.", ".dev"
            )
            == __version__
        )
    with pytest.raises(SystemExit) as status:
        main(["--version"])
    assert status.value.code == 0
    assert capsys.readouterr().out.strip() == f"stradacast {__version__}"


@pytest.fixture
def published(tmp_path):
    token = "a" * 32
    root = tmp_path / token
    var = root / "road" / "temperature"
    var.mkdir(parents=True)
    paths = ["road/zarr.json", "road/temperature/zarr.json", "state.npy"]
    for key in paths:
        (root / key).write_text("{}")
    listing = root / "SHA256SUMS"
    listing.write_text("".join(f"{checksum(root / key)}  {key}\n" for key in paths))
    (root / "manifest.json").write_text(
        json.dumps(
            dict(
                complete=True,
                versions=VERSIONS,
                groups={"road": {"temperature": {}}},
                state_digest=checksum(root / "state.npy"),
                checksums_digest=checksum(listing),
            )
        )
    )
    (tmp_path / "CURRENT").write_text(token)
    return Result.latest(str(tmp_path))


def test_pin_and_cli(published, tmp_path, capsys):
    config = tmp_path / "run.toml"
    config.write_text(
        f'include=["{Path("examples/offline.toml").resolve()}"]\n[output]\npath="."\n'
    )
    cli = ["inspect", "--config", str(config)]
    assert main([*cli, "--verify"]) == 0
    assert json.loads(capsys.readouterr().out) == published.verify()
    (published.path / "state.npy").write_bytes(b"bad")
    assert main(cli) == 0
    capsys.readouterr()
    assert main([*cli, "--verify"]) == 1
    assert json.loads(capsys.readouterr().err)["category"] == "storage"
    (tmp_path / "CURRENT").write_text("b" * 32)
    assert published.path.name == "a" * 32
    assert Result.latest(tmp_path).path.name == "b" * 32
    (tmp_path / "CURRENT").unlink()
    with pytest.raises(StorageError, match="CURRENT"):
        Result.latest(tmp_path)


@pytest.mark.parametrize(
    "damage",
    [
        "unlisted",
        "missing",
        "link",
        "linked_dir",
        "index",
        "duplicate",
        "outside",
        "state",
        "group",
        "variable",
    ],
)
def test_damage(published, damage, tmp_path):
    root = published.path
    meta = published.metadata
    listing = root / "SHA256SUMS"
    if damage == "unlisted":
        (root / "extra").touch()
    elif damage == "missing":
        (root / "state.npy").unlink()
    elif damage == "link":
        (root / "state.npy").unlink()
        (root / "state.npy").symlink_to(root / "road" / "zarr.json")
    elif damage == "linked_dir":
        (root / "link").symlink_to(tmp_path, target_is_directory=True)
    elif damage == "index":
        listing.write_text("")
    elif damage in ("outside", "duplicate"):
        key = "../CURRENT" if damage == "outside" else "state.npy"
        with listing.open("a") as f:
            f.write(f"{checksum(root / key)}  {key}\n")
        meta["checksums_digest"] = checksum(listing)
    elif damage == "state":
        meta["state_digest"] = None
    elif damage == "group":
        meta["groups"] = {"../road": {}}
    else:
        meta["groups"]["road"]["missing"] = {}
    (root / "manifest.json").write_text(json.dumps(meta))
    with pytest.raises(StorageError):
        published.verify()
