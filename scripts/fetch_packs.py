"""Download the knowledge packs of a release of github.com/fundsxml/knowledge, checked against index.json.

    python scripts/fetch_packs.py --out packs/                 # the latest release
    python scripts/fetch_packs.py --out packs/ --release v0.2.0

Uses only the standard library (it runs in the Docker build).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

REPO = "https://github.com/fundsxml/knowledge/releases"
PACK_FILE = re.compile(r"fundsxml-knowledge-[0-9A-Za-z.\-]+\.json\.gz")


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "fundsxml-knowledge-fetch"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--release", default="latest", help="a release tag, or latest (default)")
    args = ap.parse_args()
    base = f"{REPO}/latest/download/" if args.release == "latest" else f"{REPO}/download/{args.release}/"
    args.out.mkdir(parents=True, exist_ok=True)
    index = json.loads(fetch(base + "index.json"))
    for entry in index["packs"]:
        name = entry["file"]
        if not PACK_FILE.fullmatch(name):
            print(f"skipped unexpected file name {name!r}", file=sys.stderr)
            continue
        data = fetch(base + name)
        if hashlib.sha256(data).hexdigest() != entry["sha256"].lower():
            print(f"checksum mismatch: {name}", file=sys.stderr)
            return 1
        (args.out / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")
    (args.out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
