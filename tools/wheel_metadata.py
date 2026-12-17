"""Normalize transient local Cargo package IDs in generated CycloneDX metadata.

Use on unsigned locally built wheels before any signing, installation or publication.
All references are rewritten together. RECORD is regenerated for the final files.
"""

import base64
import csv
import hashlib
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path


def normalize(path: Path) -> None:
    with zipfile.ZipFile(path) as source:
        files = {k: source.read(k) for k in source.namelist()}
    if any(name.endswith((".jws", ".p7s")) for name in files):
        raise ValueError("Refusing to modify signed wheel")
    record = next(k for k in files if k.endswith(".dist-info/RECORD"))
    del files[record]
    rows = []
    for name, data in files.items():
        if name.endswith(".cyclonedx.json"):
            data = re.sub(
                rb'path\+file://[^"#]*(?:#stradacast@|/stradacast#(?=[0-9]))',
                b"pkg:cargo/stradacast@",
                data,
            )
            files[name] = data
        digest = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            .rstrip(b"=")
            .decode()
        )
        rows.append([name, "sha256=" + digest, str(len(data))])
    out = io.StringIO()
    csv.writer(out).writerows([*rows, [record, "", ""]])
    files[record] = out.getvalue().encode()
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / path.name
        with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as target:
            for name, data in files.items():
                target.writestr(name, data)
        new.replace(path)


if __name__ == "__main__":
    for item in sys.argv[1:]:
        normalize(Path(item))
