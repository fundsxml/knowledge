"""Generate the FundsXML knowledge pack from a checkout of github.com/fundsxml/schema.

    python3 -m fundsxml_knowledge                          # schema working tree -> dist/
    python3 -m fundsxml_knowledge --schema ../schema       # explicit checkout (else $FUNDSXML_SCHEMA or a sibling)
    python3 -m fundsxml_knowledge --git-ref 4.2.11         # a tagged release of the schema
    python3 -m fundsxml_knowledge --version 4.2.12         # set the version label

Standard library only (Python 3.12+).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import tempfile
from pathlib import Path

from .pack import _vkey, build_pack
from .schemarepo import HERE, export_ref, git, locate
from .xsdmodel import read_schema


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fundsxml_knowledge", description=__doc__.splitlines()[0])
    ap.add_argument("--schema", type=Path, help="schema repository checkout "
                    "(default: $FUNDSXML_SCHEMA, else ../schema or ../fundsxml_schema next to this repo)")
    ap.add_argument("--git-ref", help="build from this tag/commit of the schema repo instead of its working tree")
    ap.add_argument("--version", help="version label of the pack (default: the tag name with --git-ref; otherwise the "
                    "unreleased CHANGELOG version when newer than the version attribute, else the attribute)")
    ap.add_argument("--unreleased", action="store_true",
                    help="build the working tree as <version>-unreleased, and only if its version is newer "
                         "than every release tag of the schema repo (else do nothing)")
    ap.add_argument("--out", type=Path, default=HERE / "dist", help="output folder (default: dist/)")
    ap.add_argument("--pretty", action="store_true", help="indent the JSON")
    ap.add_argument("--no-gzip", action="store_true", help="do not also write .json.gz")
    args = ap.parse_args(argv)

    try:
        repo = locate(args.schema)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as tmp:
        root = export_ref(repo, args.git_ref, Path(tmp)) if args.git_ref else repo
        schema = read_schema(root / "include_files" / "FundsXML4.xsd")
        changelog = root / "CHANGELOG.md"
        changelog_text = changelog.read_text(encoding="utf-8") if changelog.exists() else None

        if args.git_ref:
            source = {"repository": "fundsxml/schema", "git_ref": args.git_ref,
                      "commit": git(repo, "rev-parse", args.git_ref)}
        else:
            source = {"repository": "fundsxml/schema", "commit": git(repo, "rev-parse", "HEAD"),
                      "dirty": bool(git(repo, "status", "--porcelain", "--", "include_files", "CHANGELOG.md"))}

        if args.unreleased:
            if args.git_ref:
                ap.error("--unreleased builds the working tree; do not combine it with --git-ref")
            version = pick_version(schema.version, changelog_text)
            tags = [t for t in (git(repo, "tag", "--list") or "").split() if re.fullmatch(r"\d+(\.\d+)+", t)]
            newest = max(tags, key=_vkey, default="0")
            if _vkey(version) <= _vkey(newest):
                print(f"working tree is {version}, not newer than release {newest}: nothing to build",
                      file=sys.stderr)
                return 0
            version += "-unreleased"
        elif args.version:
            version = args.version
        elif args.git_ref and re.fullmatch(r"v?\d+(\.\d+)+", args.git_ref):
            version = args.git_ref.lstrip("v")  # tags are authoritative; attributes lag behind
        else:
            version = pick_version(schema.version, changelog_text)
        pack = build_pack(schema, version, source, changelog_text)

    args.out.mkdir(parents=True, exist_ok=True)
    name = f"fundsxml-knowledge-{version}.json"
    text = json.dumps(pack, ensure_ascii=False, indent=1 if args.pretty else None,
                      separators=None if args.pretty else (",", ":"))
    (args.out / name).write_text(text + "\n", encoding="utf-8")
    if not args.no_gzip:
        with open(args.out / (name + ".gz"), "wb") as raw:  # mtime=0: same input, same bytes
            with gzip.GzipFile(filename=name, fileobj=raw, mode="wb", compresslevel=9, mtime=0) as f:
                f.write((text + "\n").encode("utf-8"))
    c = pack["counts"]
    print(f"{args.out / name}: schema {version} - {c['types']} types, {c['elements']} elements, "
          f"{c['paths']} paths, {c['fields']} fields, {len(text) / 1e6:.1f} MB", file=sys.stderr)
    for w in pack["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    return 0


def pick_version(attribute: str, changelog_text: str | None) -> str:
    """The unreleased CHANGELOG version wins over the version attribute (4.2.12 in development)."""
    if changelog_text:
        from .pack import parse_changelog
        for v in parse_changelog(changelog_text):
            if "unreleased" in v["status"].lower() and _vkey(v["version"]) > _vkey(attribute):
                return v["version"]
    return attribute


if __name__ == "__main__":
    sys.exit(main())
