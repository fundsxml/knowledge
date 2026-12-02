"""Compare two knowledge packs: what a schema version adds, removes or forgot to mark.

    python3 -m fundsxml_knowledge.diff dist/fundsxml-knowledge-4.2.11.json dist/fundsxml-knowledge-4.2.12.json
    python3 -m fundsxml_knowledge.diff OLD NEW --json

Reports
  added      new elements: the topmost of each new subtree, one line per declaration
  removed    elements that no longer exist (potentially breaking)
  no_since   added declarations without @since <new version> (on the element or its type)
  unlisted   added or removed elements whose name the CHANGELOG section of the new version does not mention
  fields     datapoint codes added or removed per template version
Exit code 1 when no_since, unlisted or removed is not empty, so it can gate a release.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def topmost(paths: set[str], universe: set[str]) -> list[str]:
    """Paths of `paths` whose parent is in `universe` (i.e. not inside another reported subtree)."""
    return sorted(p for p in paths if p.rsplit("/", 1)[0] in universe)


def _decl_map(pack: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for p, d in pack["paths"]:
        out.setdefault(p, d)
    return out


def _group(paths: list[str], decl_of: dict[str, str]) -> list[dict]:
    """One entry per declaration: the shortest path, and in how many places it occurs."""
    groups: dict[str, list[str]] = {}
    for p in paths:
        groups.setdefault(decl_of[p], []).append(p)
    out = [{"declaration": d, "path": min(ps, key=lambda x: (x.count("/"), x)), "occurrences": len(ps)}
           for d, ps in groups.items()]
    return sorted(out, key=lambda x: x["path"])


def compare(old: dict, new: dict) -> dict:
    old_decl, new_decl = _decl_map(old), _decl_map(new)
    old_paths, new_paths = set(old_decl), set(new_decl)

    added = _group(topmost(new_paths - old_paths, old_paths), new_decl)
    removed = _group(topmost(old_paths - new_paths, new_paths), old_decl)

    version = new["schema_version"]
    elements, types = new["elements"], new["types"]
    no_since = []
    for a in added:
        e = elements[a["declaration"]]
        since = e.get("since") or types.get(e.get("type"), {}).get("since")
        if since != version:
            no_since.append({**a, "since": since})

    changelog = ""
    for v in new.get("changes", {}).get("changelog", []):
        if v["version"] == version:
            changelog = "\n".join(v["sections"].values())
    unlisted = []
    if changelog:
        for kind, entries in (("added", added), ("removed", removed)):
            for a in entries:
                if a["path"].rsplit("/", 1)[1] not in changelog:
                    unlisted.append({"change": kind, **a})

    def codes(pack):
        out = {}
        for f in pack["fields"]:
            out.setdefault(f"{f['template']} {f['version']}".strip(), set()).add(f["code"])
        return out

    oc, nc = codes(old), codes(new)
    fields = {}
    for t in sorted(set(oc) | set(nc)):
        a = sorted(nc.get(t, set()) - oc.get(t, set()))
        r = sorted(oc.get(t, set()) - nc.get(t, set()))
        if a or r:
            fields[t] = {"added": a, "removed": r, "new_template": t not in oc}

    return {
        "old": old["schema_version"], "new": version,
        "added": added, "removed": removed, "no_since": no_since, "unlisted": unlisted, "fields": fields,
    }


def _line(a: dict) -> str:
    more = f" (+{a['occurrences'] - 1} more places)" if a["occurrences"] > 1 else ""
    return f"- {a['path']}{more}"


def render(r: dict) -> str:
    out = [f"# FundsXML {r['old']} -> {r['new']}", ""]
    out.append(f"## Added ({len(r['added'])} declarations)")
    out += [_line(a) for a in r["added"]] or ["- none"]
    out += ["", f"## Removed ({len(r['removed'])}) - potentially breaking"]
    out += [_line(a) for a in r["removed"]] or ["- none"]
    out += ["", f"## Added without @since {r['new']} ({len(r['no_since'])})"]
    out += [f"{_line(a)} - @since {a['since']}" for a in r["no_since"]] or ["- none"]
    out += ["", f"## Not mentioned in the CHANGELOG of {r['new']} ({len(r['unlisted'])})"]
    out += [f"- {a['change']}: {a['path']}" for a in r["unlisted"]] or ["- none"]
    out += ["", "## Datapoints per template"]
    if not r["fields"]:
        out.append("- no change")
    for t, c in r["fields"].items():
        if c["new_template"]:
            out.append(f"- {t}: new template, {len(c['added'])} datapoints")
            continue
        parts = []
        if c["added"]:
            parts.append("added " + ", ".join(c["added"]))
        if c["removed"]:
            parts.append("removed " + ", ".join(c["removed"]))
        out.append(f"- {t}: " + "; ".join(parts))
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fundsxml_knowledge.diff", description=__doc__.splitlines()[0])
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    args = ap.parse_args(argv)
    r = compare(load(args.old), load(args.new))
    print(json.dumps(r, indent=1, ensure_ascii=False) if args.json else render(r), end="")
    return 1 if (r["no_since"] or r["unlisted"] or r["removed"]) else 0


if __name__ == "__main__":
    sys.exit(main())
