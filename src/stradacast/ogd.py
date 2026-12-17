"""Exact-cycle access to the MeteoSwiss STAC catalogue."""

import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, urlopen

ROOT = "https://data.geo.admin.ch/api/stac/v1"


class AcquisitionError(RuntimeError):
    """Public diagnostic safe to log without temporary access URLs."""


def _request(url: str, body: dict | None = None):
    try:
        return urlopen(
            Request(
                url,
                data=json.dumps(body).encode() if body else None,
                headers={"Content-Type": "application/json"} if body else {},
            ),
            timeout=90,
        )
    except (URLError, TimeoutError) as exc:
        raise AcquisitionError(
            f"OGD request failed ({getattr(exc, 'code', 'connection')}). Check access and cycle availability."
        ) from None


def _lookup(model: str, cycle: datetime, field: str, lead: int, perturbed: bool) -> str:
    collection = f"ch.meteoschweiz.ogd-forecasting-icon-{model}"
    if field in ("GRID", "HHL"):
        with _request(f"{ROOT}/collections/{collection}") as req:
            return json.load(req)["assets"][
                f"{'horizontal' if field == 'GRID' else 'vertical'}_constants_icon-{model}-eps.grib2"
            ]["href"]
    props = {
        "forecast:reference_datetime": cycle.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "forecast:variable": field,
        "forecast:perturbed": perturbed,
        "forecast:horizon": f"P{lead // 24}DT{lead % 24:02}H00M00S",
    }
    with _request(f"{ROOT}/search", {"collections": [collection], **props}) as req:
        data = json.load(req)
    found = data["features"]
    urls = {}
    if found and not any(x.get("rel") == "next" for x in data.get("links", [])):
        for item in found:
            p = item["properties"]
            if (
                item["collection"] == collection
                and all(p[k] == v for k, v in props.items())
                and datetime.fromisoformat(p["datetime"])
                == cycle + timedelta(hours=lead)
                and len(item["assets"]) == 1
            ):
                url = next(iter(item["assets"].values()))["href"]
                parts = urlsplit(url)
                args = tuple(
                    (k, v)
                    for k, v in parse_qsl(parts.query)
                    if k not in ("AWSAccessKeyId", "Signature", "Expires")
                )
                urls[(parts.scheme, parts.netloc, parts.path, args)] = url
            else:
                raise AcquisitionError("Mismatched catalogue record.")
        if len(urls) == 1:
            return next(iter(urls.values()))
    raise AcquisitionError(
        "Missing, ambiguous or mismatched STAC item. Check publication and retention."
    )


def checksum(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(
    root: Path,
    model: str,
    cycle: datetime,
    field: str,
    lead: int = 0,
    perturbed: bool = False,
) -> Path:
    """Cache one exact asset locally. Reject inconsistent committed bytes."""
    if (
        model not in ("ch1", "ch2")
        or cycle.utcoffset() != timedelta(0)
        or not field.replace("_", "").isalnum()
    ):
        raise ValueError("Invalid model, UTC cycle or field")
    key = (
        f"{model}-{cycle:%Y%m%d%H%M%S}-{lead}-{field}-{'eps' if perturbed else 'ctrl'}"
    )
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{key}.grib2"
    sha = target.with_suffix(".sha256")
    if target.exists() and sha.exists():
        if checksum(target) != sha.read_text().strip():
            raise AcquisitionError(
                f"{key} checksum mismatch. Remove damaged cache entry and retry."
            )
        return target
    try:
        url = _lookup(model, cycle, field, lead, perturbed)
        with tempfile.TemporaryDirectory(dir=root, prefix=".stradacast-") as tmp:
            path = Path(tmp) / target.name
            with _request(url) as response, path.open("wb") as dest:
                while block := response.read(1024 * 1024):
                    dest.write(block)
                if (
                    response.getheader("Content-Length")
                    and int(response.getheader("Content-Length")) != dest.tell()
                ):
                    raise AcquisitionError("Truncated download")
            with path.open("rb") as f:
                if f.read(4) != b"GRIB":
                    raise AcquisitionError("Expected GRIB")
                f.seek(-4, os.SEEK_END)
                if f.read() != b"7777":
                    raise AcquisitionError("Missing GRIB terminator")
            digest = Path(tmp) / sha.name
            digest.write_text(checksum(path) + "\n")
            path.replace(target)
            digest.replace(sha)
    except (KeyError, ValueError, AcquisitionError) as e:
        raise AcquisitionError(f"{key}: {e}") from None
    return target
