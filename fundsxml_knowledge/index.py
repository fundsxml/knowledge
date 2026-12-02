"""Write index.json for a folder of packs: what a client downloads to find the pack for a schema version.

    python3 -m fundsxml_knowledge.index dist/

Lists every fundsxml-knowledge-<version>.json.gz with schema version, file, size, sha256, the commit
of fundsxml/schema it was built from, and whether that version is released.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from pathlib import Path

from .pack import FORMAT_VERSION, _vkey


def build_index(folder: Path) -> dict:
    entries = []
    for f in folder.glob("fundsxml-knowledge-*.json.gz"):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            pack = json.load(fh)
        version = pack["schema_version"]
        entries.append({
            "schema_version": version,
            "released": not version.endswith("-unreleased"),
            "file": f.name,
            "size": f.stat().st_size,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "format_version": pack["format_version"],
            "schema_commit": pack["source"].get("commit"),
            "counts": pack["counts"],
        })
    entries.sort(key=lambda e: _vkey(e["schema_version"].removesuffix("-unreleased")))
    released = [e["schema_version"] for e in entries if e["released"]]
    return {
        "format": "fundsxml-knowledge-index",
        "format_version": FORMAT_VERSION,
        "latest_released": released[-1] if released else None,
        "packs": entries,
    }


def main(argv: list[str] | None = None) -> int:
    folder = Path((argv or sys.argv[1:] or ["dist"])[0])
    index = build_index(folder)
    (folder / "index.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"{folder / 'index.json'}: {len(index['packs'])} packs, latest released {index['latest_released']}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
