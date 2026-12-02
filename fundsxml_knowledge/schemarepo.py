"""Find and read a checkout of the FundsXML schema repository (github.com/fundsxml/schema)."""

from __future__ import annotations

import os
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ENV = "FUNDSXML_SCHEMA"
# Checked in this order when neither --schema nor FUNDSXML_SCHEMA is given.
SIBLINGS = ("schema", "fundsxml_schema", "fundsxml-schema")


def is_schema_repo(path: Path) -> bool:
    return (path / "include_files" / "FundsXML4.xsd").is_file()


def locate(explicit: Path | None = None) -> Path:
    """The schema checkout: --schema, then $FUNDSXML_SCHEMA, then a sibling folder of this repo."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    elif os.environ.get(ENV):
        candidates.append(Path(os.environ[ENV]))
    else:
        candidates += [HERE.parent / name for name in SIBLINGS]
    for c in candidates:
        if is_schema_repo(c):
            return c.resolve()
    tried = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        f"no FundsXML schema checkout found (tried {tried}); "
        f"clone github.com/fundsxml/schema and pass --schema or set {ENV}"
    )


def git(repo: Path, *args: str) -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def export_ref(repo: Path, ref: str, into: Path) -> Path:
    """Extract include_files/ and CHANGELOG.md of a git ref of the schema repo into a folder."""
    archive = into / "ref.tar"
    with open(archive, "wb") as f:
        subprocess.run(["git", "-C", str(repo), "archive", ref], check=True, stdout=f)
    with tarfile.open(archive) as t:
        members = [m for m in t.getmembers()
                   if m.name.startswith("include_files/") or m.name == "CHANGELOG.md"]
        t.extractall(into, members=members, filter="data")
    return into
