"""Check the traceability ledger. Does not assess the scientific evidence."""

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r"\b[A-Z]+-\d\d\b")


def check() -> None:
    spec = set(ID.findall((ROOT / "SPECIFICATION.md").read_text()))
    phases = [
        ID.findall(row)
        for row in (ROOT / "ROADMAP.md").read_text().splitlines()
        if row.startswith("**Primary IDs**")
    ]
    expected = {key: i for i, group in enumerate(phases) for key in group}
    if (
        len(phases) != 10
        or len(spec) != 105
        or sum(map(len, phases)) != len(spec)
        or spec != set(expected)
    ):
        raise ValueError("Reconcile the requirement IDs and primary phases")
    ledger = ROOT / "docs" / "acceptance.md"
    seen = set()
    status: Counter[str] = Counter()
    for line in ledger.read_text().splitlines():
        if not re.match(r"^\| \d", line):
            continue
        phase, ids, state, evidence = (s.strip() for s in line.strip("|").split("|"))
        if state not in {"Checked", "Partial", "Pending", "Deferred"}:
            raise ValueError(state)
        references = re.findall(r"\]\(([^)]+)\)", evidence)
        if not references or any(not (ledger.parent / p).is_file() for p in references):
            raise ValueError(f"Missing evidence reference for {ids}")
        for key in ids.split(", "):
            if key in seen or expected.get(key) != int(phase):
                raise ValueError(f"Repeated, misplaced or unknown requirement {key}")
            seen.add(key)
            status[state] += 1
    if seen != spec:
        raise ValueError(f"Missing requirements {sorted(spec - seen)}")
    print(f"{len(seen)} mapped requirements across {len(phases)} phases", dict(status))


if __name__ == "__main__":
    check()
