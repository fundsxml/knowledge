"""Answer questions from a knowledge pack: find elements, describe a place, map datapoints.

Pure standard library and plain dicts in and out, so the MCP server, tests and other
tools share one implementation. All results are JSON-serialisable and kept small: an
agent gets the facts it asked for and can ask again for more.
"""

from __future__ import annotations

import gzip
import math
import json
import os
import re
from pathlib import Path

from .schemarepo import HERE

PACK_ENV = "FUNDSXML_KNOWLEDGE_PACK"
ROOT = "/FundsXML4"
MAX_CHILDREN = 200
MAX_ENUM = 150
MAX_RESULTS = 50
MAX_CHILD_VALUES = 40
MAX_FIELD_VALUES = 60
MAX_SIMILAR = 10
MAX_NAMED = 5
MAX_MEANING = 40

# What people call a template -> the template id in the pack.
TEMPLATE_ALIASES = {
    "emt": "EMT", "mifid": "EMT", "eet": "EET", "esg": "EET", "sfdr": "EET",
    "tpt": "TPT", "sii": "TPT", "solvency": "TPT", "solvencyii": "TPT", "solvency2": "TPT",
    "ept": "EPT", "priips": "EPT", "cept": "EPT", "eft": "EFT", "kiid": "KIID", "emir": "EMIR",
    "priips-kid": "PRIIPs-KID", "kid": "PRIIPs-KID",
}


def _vkey(v: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"[._]", v)] if v else []


def pack_version_key(v: str) -> tuple:
    """Order of pack versions: 4.2.9 < 4.2.11 < 4.2.12-unreleased < 4.2.12."""
    base, _, suffix = v.partition("-")
    return [int(x) if x.isdigit() else -1 for x in re.split(r"[._]", base)], suffix == ""


def default_pack() -> Path:
    """$FUNDSXML_KNOWLEDGE_PACK, else the newest pack in dist/."""
    if os.environ.get(PACK_ENV):
        return Path(os.environ[PACK_ENV])
    packs = sorted(
        (HERE / "dist").glob("fundsxml-knowledge-*.json*"),
        key=lambda p: (pack_version_key(p.name.removeprefix("fundsxml-knowledge-").split(".json")[0]),
                       p.suffix == ".json"),
    )
    if not packs:
        raise FileNotFoundError(f"no pack in {HERE / 'dist'}; run python3 -m fundsxml_knowledge or set {PACK_ENV}")
    return packs[-1]


def load_pack(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _words(text: str) -> list[str]:
    """CamelCase, snake_case and plain text -> lower-case words; ä, ö, ü, ß written as ae, oe, ue, ss, as the
    German documentation of older schema versions does."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    return [w for w in re.split(r"[^0-9A-Za-zÀ-ÿ]+", text.lower().translate(_UMLAUTS)) if w]


# Places where the core model is repeated; a path through them is a second choice.
_DETOURS = ("/Subfunds/", "/Segments/", "/Benchmarks/", "/PositionsDecomposed/", "/ShareClass/Portfolios/",
            "/Underlyings/", "/RegulatoryReportings/", "/CountrySpecificData/")
STOPWORDS = set("""a an and are as at be by for from has have in is it its of on or the this to was with which
der die das den dem des ein eine einer eines und oder ist sind von vom zu zum zur im in mit für auf bei als
""".split())


def _match(word: str, nwords: set[str], dwords: set[str]) -> int:
    """How a query word matches a declaration: 3 a name word, 2 the start of one, 1 a documentation word."""
    if word in nwords:
        return 3
    if len(word) > 3 and any(n.startswith(word) or word.startswith(n) and len(n) > 3 for n in nwords):
        return 2
    return 1 if word in dwords else 0


def _detour(path: str) -> int:
    return sum(1 for d in _DETOURS if d in path)


def _clip(text: str | None, n: int) -> str | None:
    if text is None or len(text) <= n:
        return text
    return text[: n - 1].rstrip() + "…"


def _meaning(doc: str | None) -> str | None:
    """A code's meaning in a few words: its English doc up to the first ';', and before a ':' if it has one."""
    if not doc:
        return None
    short = doc.split(";", 1)[0].split(":", 1)[0].strip()
    return _clip(short, MAX_MEANING)


def _same_name(a: str, b: str) -> bool:
    return a == b or a == b + "s" or b == a + "s"


def _in_order(wanted: list[str], have: list[str]) -> int:
    """How many of `wanted` occur in `have` in the same order, matched from the end."""
    n, j = 0, len(have) - 1
    for w in reversed(wanted):
        k = j
        while k >= 0 and not _same_name(have[k], w):
            k -= 1
        if k >= 0:
            n, j = n + 1, k - 1
    return n


class Knowledge:
    def __init__(self, pack: dict):
        self.pack = pack
        self.version = pack["schema_version"]
        self.elements: dict[str, dict] = pack["elements"]
        self.types: dict[str, dict] = pack["types"]
        self.by_path: dict[str, list[str]] = {}
        self.paths_of: dict[str, list[str]] = {}
        for path, decl in pack["paths"]:
            self.by_path.setdefault(path, []).append(decl)
            self.paths_of.setdefault(decl, []).append(path)
        self.recursive = set(pack.get("recursive_paths", []))
        self.fields_at: dict[str, list[dict]] = {}
        for f in pack["fields"]:
            self.fields_at.setdefault(f["path"], []).append(f)
        self.templates = pack["templates"]
        # curated search synonyms: a query word -> words of element names and documentation
        self.synonyms: dict[str, list[str]] = pack.get("synonyms", {})
        # curated core sources of template datapoints, by (template, code) and by core path
        self.sources_of: dict[tuple[str, str], list[dict]] = {}
        self.derived_from: dict[str, list[dict]] = {}
        self.codes_of: dict[tuple[str, str], set[str]] = {}
        for f in pack["fields"]:
            self.codes_of.setdefault((f["template"], f["version"]), set()).add(f["code"].lower())
        for s in pack.get("sources", []):
            for c in s["codes"]:
                self.sources_of.setdefault((s["template"], c.lower()), []).append(s)
            for p in s["paths"]:
                self.derived_from.setdefault(p, []).append(s)
        # search index per declaration: name words, documentation words (en, de), and word rarity
        self._index = []
        df: dict[str, int] = {}
        for decl, e in self.elements.items():
            if decl not in self.paths_of:
                continue  # declared but not reachable from the root
            doc = e.get("doc", {})
            nwords = set(_words(e["name"]))
            dwords = set(_words(doc.get("en", ""))) | set(_words(doc.get("de", "")))
            self._index.append((decl, e["name"].lower(), nwords, dwords))
            for w in nwords | dwords:
                df[w] = df.get(w, 0) + 1
        n = len(self._index)
        self._idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}
        self._idf_max = math.log(n + 1)

    @classmethod
    def open(cls, path: Path | None = None) -> "Knowledge":
        return cls(load_pack(path or default_pack()))

    # ----------------------------------------------------------- helpers
    def shortest_path(self, decl: str) -> str:
        """The canonical place of a declaration: the main structure before its secondary copies."""
        return min(self.paths_of[decl], key=lambda p: (_detour(p), p.count("/"), p))

    def _doc(self, node: dict, lang: str, n: int | None = None) -> str | None:
        doc = node.get("doc") or {}
        text = doc.get(lang) or doc.get("en")
        return _clip(text, n) if n else text

    def _since(self, e: dict) -> str | None:
        return e.get("since") or self.types.get(e.get("type") or "", {}).get("since")

    def _type_summary(self, type_name: str | None) -> dict:
        if not type_name:
            return {}
        if type_name.startswith(("xs:", "ds:")):
            return {"type": type_name}
        t = self.types.get(type_name, {})
        out = {"type": None if t.get("anonymous") else type_name, "content": t.get("kind")}
        if t.get("kind") == "simple":
            out["builtin_base"] = t.get("builtin_base") or t.get("base")
        elif t.get("text"):
            out["text_type"] = t["text"]
        return {k: v for k, v in out.items() if v}

    def normalise_path(self, path: str) -> str:
        """Accept /FundsXML4/a/b, a/b, prefixes (fx:a) and positions (a[2])."""
        path = path.strip()
        parts = [re.sub(r"\[\d+\]$", "", p.split(":")[-1]) for p in path.strip("/").split("/") if p]
        if parts and parts[0] == "FundsXML4":
            parts = parts[1:]
        return "/".join([ROOT, *parts]) if parts else ROOT

    def resolve(self, path: str) -> list[str]:
        """Full paths for a full path or a unique-enough path suffix such as Position/Future/InitialMargin."""
        p = self.normalise_path(path)
        if p in self.by_path:
            return [p]
        suffix = "/" + p.removeprefix(ROOT + "/")
        return sorted((x for x in self.by_path if x.endswith(suffix)), key=lambda x: (x.count("/"), x))

    # -------------------------------------------------------------- tools
    def overview(self) -> dict:
        return {
            "schema_version": self.version,
            "source": self.pack.get("source"),
            "counts": self.pack.get("counts"),
            "top_level": [self.elements[c]["name"] for c in
                          self.types[self.elements["FundsXML4"]["type"]]["children"]],
            "templates": [
                {k: t[k] for k in ("template", "version", "container", "fields") if t.get(k) not in (None, "")}
                for t in self.templates
            ],
            "versions_with_new_elements": list(self.pack["changes"]["since"].keys()),
        }

    def find_element(self, query: str, lang: str = "en", under: str | None = None,
                     limit: int = 15) -> dict:
        """Rank declarations by rare query words in the name (strong) and documentation (weaker).

        Declarations with the same name and documentation (the same field in several template
        versions or contexts) are returned once, with how many there are."""
        limit = max(1, min(limit, MAX_RESULTS))
        q_words = [w for w in _words(query) if w not in STOPWORDS] or _words(query)
        if not q_words:
            return {"query": query, "results": [], "total": 0}
        q_join = "".join(q_words)
        under_prefix = self.normalise_path(under) if under else None
        # each query word with its synonyms: the group counts once, with the best match, and more when several
        # of its words match (Rücknahmepreis: redemption and price); weighted by the rarity of the word or, when
        # the schema does not use it, of its most common synonym
        q_groups = [[w] + [a for a in self.synonyms.get(w, []) if a != w] for w in q_words]
        weights = [self._idf[g[0]] if g[0] in self._idf
                   else min((self._idf[a] for a in g[1:] if a in self._idf), default=self._idf_max)
                   for g in q_groups]
        total_weight = sum(weights)
        scored = []
        for decl, lname, nwords, dwords in self._index:
            if under_prefix and not any(p == under_prefix or p.startswith(under_prefix + "/")
                                        for p in self.paths_of[decl]):
                continue
            score = covered = 0.0
            for group, idf in zip(q_groups, weights):
                matches = [m for m in (_match(w, nwords, dwords) for w in group) if m]
                factor = max(matches) + 0.5 * (len(matches) - 1) if matches else 0
                if factor:
                    score += factor * idf
                    covered += idf
            if score == 0:
                continue
            score *= (covered / total_weight) ** 2
            if lname == q_join:
                score *= 2
            canonical = self.shortest_path(decl)
            score *= 0.8 ** _detour(canonical)
            if self.elements[decl].get("deprecated"):
                score *= 0.5
            scored.append((score, decl, canonical))
        scored.sort(key=lambda x: (-x[0], x[2].count("/"), x[1]))
        groups: dict[tuple, list] = {}
        for score, decl, canonical in scored:
            e = self.elements[decl]
            key = (e["name"], (e.get("doc") or {}).get("en", ""))
            groups.setdefault(key, []).append((score, decl, canonical))
        results = []
        for members in list(groups.values())[:limit]:
            score, decl, canonical = members[0]
            e = self.elements[decl]
            r = {
                "name": e["name"],
                "path": canonical,
                "places": sum(len(self.paths_of[d]) for _, d, _ in members),
                **self._type_summary(e.get("type")),
                "doc": self._doc(e, lang, 160),
                "since": self._since(e),
                "deprecated": e.get("deprecated"),
            }
            if len(members) > 1:
                r["same_field_elsewhere"] = [c for _, _, c in members[1:6]]
            elif r["places"] > 1:
                r["other_places"] = sorted((p for p in self.paths_of[decl] if p != canonical),
                                           key=lambda p: (_detour(p), p.count("/"), p))[:5]
            codes = sorted({f"{f['template']} {f['version']} {f['code']}".strip()
                            for _, d, _ in members for p in self.paths_of[d]
                            for f in self.fields_at.get(p, []) if f["kind"] == "field"})
            if codes:
                r["datapoints"] = codes[:10]
            results.append({k: v for k, v in r.items() if v is not None})
        return {"query": query, "schema_version": self.version, "total": len(groups), "results": results}

    def describe(self, path: str, attribute: str | None = None, lang: str = "en") -> dict:
        if path.rsplit("/", 1)[-1].startswith("@"):
            path, attribute = path.rsplit("/", 1)[0], path.rsplit("/@", 1)[-1]
        matches, guessed = self.resolve(path), None
        if not matches:
            # a guessed path: if the declared paths most like it are all the same element, describe that one
            close, matches = self._similar_paths(path)
            if not close or len({tuple(self.by_path[m]) for m in matches}) > 1:
                return self._not_found(path, matches)
            guessed = self.normalise_path(path)
        if len(matches) > 1 and len({tuple(self.by_path[m]) for m in matches}) > 1:
            # different declarations (not just the same element reused in several places)
            return {
                "found": False, "ambiguous": True, "schema_version": self.version,
                "message": f"{len(matches)} paths with different declarations end with this suffix; "
                           "give more of the path",
                "candidates": matches[:20], "total": len(matches),
            }
        full = matches[0] if len(matches) == 1 or guessed else self.shortest_path(self.by_path[matches[0]][0])
        decls = self.by_path[full]
        out = {"found": True, "schema_version": self.version, "path": full}
        if guessed:
            out["requested_path"] = guessed
            out["resolved"] = "nothing is declared at the requested path; this is the element whose path is most like it"
        if len(decls) > 1:
            out["note"] = "the same name is declared in more than one choice branch; all are described"
        descs = [self._describe_decl(full, d, attribute, lang) for d in decls]
        if len(descs) == 1:
            out.update(descs[0])
        else:
            out["declarations"] = descs
        return out

    def _describe_decl(self, path: str, decl: str, attribute: str | None, lang: str) -> dict:
        e = self.elements[decl]
        t = self.types.get(e.get("type") or "", {})
        if attribute:
            for a in t.get("attributes", []):
                if a["name"] == attribute:
                    out = {"kind": "attribute", "element": e["name"], "name": a["name"], "use": a["use"],
                           **self._simple_details(a.get("type")), "doc": self._doc(a, lang)}
                    for k in ("default", "fixed", "since", "deprecated"):
                        if k in a:
                            out[k] = a[k]
                    return {k: v for k, v in out.items() if v not in (None, [], {})}
            return {"kind": "attribute", "error": f"{e['name']} has no attribute {attribute}",
                    "attributes": [a["name"] for a in t.get("attributes", [])]}
        out: dict = {
            "kind": "element", "name": e["name"], "declaration": decl, "module": e.get("module"),
            **self._type_summary(e.get("type")),
            "min": e["min"], "max": e["max"], "required": e["required"],
            "choice_with": [c for c in e.get("choice", []) if c != e["name"]] or None,
            "since": self._since(e), "deprecated": e.get("deprecated"),
            "doc": self._doc(e, lang),
            "examples": e.get("examples"),
        }
        for k in ("default", "fixed", "nillable", "identity"):
            if k in e:
                out[k] = e[k]
        if t.get("kind") == "simple" or (e.get("type") or "").startswith("xs:"):
            out.update(self._simple_details(e.get("type")))
        elif t:
            if t.get("text"):
                out.update({f"text_{k}": v for k, v in self._simple_details(t["text"]).items()})
            if t.get("base") and not self.types.get(t["base"], {}).get("anonymous"):
                out["base_type"] = t["base"]
            out["attributes"] = [
                {k: v for k, v in {"name": a["name"], "use": a["use"], "type": a.get("type"),
                                   "doc": self._doc(a, lang, 160)}.items() if v}
                for a in t.get("attributes", [])
            ] or None
            children = t.get("children", [])
            out["children"] = [self._child(c, lang) for c in children[:MAX_CHILDREN]] or None
            if len(children) > MAX_CHILDREN:
                out["children_total"] = len(children)
            if t.get("asserts"):
                out["asserts"] = t["asserts"]
        if path in self.recursive:
            out["recursive"] = "the type repeats an ancestor; its children are those of the ancestor"
        fields = self.fields_at.get(path, [])
        ranges = [f for p, fs in self.fields_at.items() if path.startswith(p + "/")
                  for f in fs if f["kind"] == "range"]
        if fields or ranges:
            out["datapoints"] = [self._field(f) for f in fields + ranges]
        others = [p for p in self.paths_of[decl] if p != path]
        if others:
            out["same_declaration_elsewhere"] = {"total": len(others), "paths": others[:8]}
        return {k: v for k, v in out.items() if v not in (None, [], {})}

    def _child(self, decl: str, lang: str) -> dict:
        c = self.elements[decl]
        out = {"name": c["name"], **self._type_summary(c.get("type")), "min": c["min"], "max": c["max"],
               "required": c["required"], "since": self._since(c), "deprecated": c.get("deprecated") and True,
               "choice": c.get("choice"), "doc": self._doc(c, lang, 120),
               "values": [v["value"] for v in enum] if 0 < len(enum := self._enumeration(c)) <= MAX_CHILD_VALUES
               else None}
        meanings = {v["value"]: m for v in enum if (m := _meaning((v.get("doc") or {}).get("en")))}
        if out["values"] and meanings:
            out["value_meanings"] = meanings
        return {k: v for k, v in out.items() if k in ("min", "max", "required") or v not in (None, [], False)}

    def _enumeration(self, e: dict) -> list[dict]:
        """The codes of an element of simple type or with simple content, else []."""
        t = self.types.get(e.get("type") or "", {})
        if t.get("kind") != "simple":
            t = self.types.get(t.get("text") or "", {})
        return t.get("enumeration") or []

    def _simple_details(self, type_name: str | None) -> dict:
        if not type_name:
            return {}
        if type_name.startswith("xs:"):
            return {"type": type_name}
        t = self.types.get(type_name, {})
        out: dict = {}
        if not t.get("anonymous"):
            out["type"] = type_name
        if t.get("builtin_base") or t.get("base"):
            out["builtin_base"] = t.get("builtin_base") or t.get("base")
        if t.get("facets"):
            out["facets"] = t["facets"]
        if t.get("union"):
            out["union"] = t["union"]
        enum = t.get("enumeration") or []
        if enum:
            out["enumeration"] = [
                {"value": v["value"], **({"doc": _clip(v["doc"].get("en"), 160)} if v.get("doc") else {})}
                for v in enum[:MAX_ENUM]
            ]
            if len(enum) > MAX_ENUM:
                out["enumeration_total"] = len(enum)
        if t.get("doc") and not t.get("anonymous"):
            out["type_doc"] = _clip(t["doc"].get("en"), 300)
        return out

    def _similar_paths(self, path: str) -> tuple[bool, list[str]]:
        """For a path that does not exist: the declared paths that end in the same element name and contain the
        most of its other names in the same order, gaps allowed, and of those the ones with the fewest names of
        their own, shortest first. Names are compared without case, all but the last also with or without a plural
        s. The flag says whether they are close: at least two names shared, every name of the guess among them, and
        no more names of their own than shared ones. (False, []) when not even the last name is declared anywhere."""
        names = [x.lower() for x in self.normalise_path(path).split("/")[2:]]
        if not names:
            return False, []
        best, found = (0, 0), []
        for x in self.by_path:
            have = x.lower().split("/")[2:]
            if not have or have[-1] != names[-1]:
                continue
            shared = 1 + _in_order(names[:-1], have[:-1])
            rank = (shared, shared - len(have))
            if rank > best:
                best, found = rank, [x]
            elif rank == best:
                found.append(x)
        shared, own = best[0], -best[1]
        return 2 <= shared == len(names) and own <= shared, sorted(found, key=lambda x: (x.count("/"), x))

    def _not_found(self, path: str, similar: list[str] | None = None) -> dict:
        p = self.normalise_path(path)
        parts = p.split("/")
        nearest = ROOT
        for i in range(len(parts), 2, -1):
            # the longest declared start of the path, or the longest start that ends one declared element's paths
            cand = "/".join(parts[:i])
            if cand in self.by_path:
                nearest = cand
                break
            found = self.resolve(cand)
            if found and len({tuple(self.by_path[m]) for m in found}) == 1:
                nearest = found[0]
                break
        decl = self.by_path[nearest][0]
        t = self.types.get(self.elements[decl].get("type") or "", {})
        groups: dict[tuple, str] = {}  # one path for each declaration, the shortest first
        for m in similar or []:
            groups.setdefault(tuple(self.by_path[m]), m)
        return {
            "found": False, "schema_version": self.version, "path": p,
            "nearest_existing_path": nearest,
            "children_of_nearest": [self.elements[c]["name"] for c in t.get("children", [])],
            **({"similar_paths": list(groups.values())[:MAX_SIMILAR]} if groups else {}),
            **({"similar_paths_total": len(groups)} if len(groups) > MAX_SIMILAR else {}),
            **({"named_like": named} if not groups and len(parts) > 2
               and (named := self._named_like(parts[-1])) else {}),
        }

    def _named_like(self, name: str) -> list[dict]:
        """Elements found by searching for the words of a name that no element has."""
        return [{k: r[k] for k in ("name", "path", "deprecated") if k in r}
                for r in self.find_element(name, limit=MAX_NAMED)["results"]]

    def _field(self, f: dict) -> dict:
        out = {"template": f["template"], "version": f["version"], "code": f["code"]}
        if f["kind"] == "range":
            out["code"] = f"{f['code']}-{f['to']}"
            out["range"] = True
        if f.get("label"):
            out["label"] = f["label"]
        out["path"] = f["path"]
        return out

    def _with_sources(self, f: dict) -> dict:
        """A datapoint with the core elements it can be generated from."""
        out = self._field(f)
        code = f["code"].lower()
        found = self.sources_of.get((f["template"], code), [])
        if not found and re.fullmatch(r"a\d+[a-z]?", code) \
                and code[1:] not in self.codes_of.get((f["template"], f["version"]), set()):
            found = self.sources_of.get((f["template"], code[1:]), [])  # TPT up to V7 writes A46 for 46
        if found:
            out["core_sources"] = [{"paths": s["paths"], "how": s["how"]} for s in found]
        decls = self.by_path.get(f["path"], [])
        enum = self._enumeration(self.elements[decls[0]]) if decls else []
        if enum:
            out["values"] = [{"value": v["value"], **({"doc": _clip(v["doc"].get("en"), 80)} if v.get("doc") else {})}
                             for v in enum[:MAX_FIELD_VALUES]]
            if len(enum) > MAX_FIELD_VALUES:
                out["values_total"] = len(enum)
        return out

    def template_id(self, template: str) -> str | None:
        key = template.strip().lower().replace(" ", "").replace("_", "")
        if key in TEMPLATE_ALIASES:
            return TEMPLATE_ALIASES[key]
        known = {t["template"].lower(): t["template"] for t in self.templates}
        return known.get(key)

    def map_field(self, template: str | None = None, code: str | None = None, version: str | None = None,
                  path: str | None = None) -> dict:
        """Datapoint -> element path, or element path -> datapoints."""
        if path:
            matches = self.resolve(path)
            if len(matches) != 1:
                return {"found": False, "message": "path not found or ambiguous", "candidates": matches[:20]}
            full = matches[0]
            hits = [f for f in self.fields_at.get(full, [])]
            hits += [f for p, fs in self.fields_at.items() if full.startswith(p + "/") for f in fs
                     if f["kind"] == "range"]
            tid = self.template_id(template) if template else None
            hits = [f for f in hits if not tid or f["template"] == tid]
            derived = [{"template": s["template"], "codes": s["codes"], "how": s["how"]}
                       for s in self.derived_from.get(full, []) if not tid or s["template"] == tid]
            out = {"found": bool(hits or derived), "schema_version": self.version, "path": full,
                   "datapoints": [self._field(f) for f in hits]}
            if derived:
                out["feeds_datapoints"] = derived
            return out

        if not template:
            return {"error": "give template and code, or path"}
        tid = self.template_id(template)
        versions = sorted({t["version"] for t in self.templates if t["template"] == tid}, key=_vkey)
        if not tid or not versions:
            return {"error": f"unknown template {template}",
                    "templates": sorted({t["template"] for t in self.templates})}
        ver = version or versions[-1]
        if ver not in versions:
            # accept "4.3" for "4.3", "8" for "8.0", "V1.1.3" for "1.1.3"
            v2 = ver.lstrip("vV")
            ver = next((v for v in versions if v == v2 or v == v2 + ".0"), None)
            if ver is None:
                return {"error": f"{tid} has no version {version}", "versions": versions}
        fields = [f for f in self.pack["fields"] if f["template"] == tid and f["version"] == ver]
        if not code:
            return {"template": tid, "version": ver, "versions": versions,
                    "datapoints": len([f for f in fields if f["kind"] == "field"]),
                    "message": "give code to look one up"}
        c = code.strip()
        exact = [f for f in fields if f["kind"] == "field" and f["code"].lower() == c.lower()]
        if not exact and c.isdigit():  # "56" vs "A56", "5115" vs "05115"
            exact = [f for f in fields if f["kind"] == "field"
                     and (f["code"].lstrip("A").lstrip("0") == c.lstrip("0"))]
        ranges = []
        if c.isdigit():
            n = int(c)
            ranges = [f for f in fields if f["kind"] == "range" and int(f["code"]) <= n <= int(f["to"])]
            ranges.sort(key=lambda f: int(f["to"]) - int(f["code"]))
        out = {"template": tid, "version": ver, "code": c, "schema_version": self.version,
               "found": bool(exact or ranges), "datapoints": [self._with_sources(f) for f in exact]}
        if ranges:
            out["within_ranges"] = [self._field(f) for f in ranges[:5]]
            if not exact:
                out["note"] = ("the schema documents this datapoint only as part of a group; "
                               "describe the narrowest range path to see its children")
        if len(exact) > 1:
            out["note"] = "the code is documented at more than one element; check the labels"
        if not out["found"]:
            other = sorted({f["version"] for f in self.pack["fields"]
                            if f["template"] == tid and f["code"].lower() == c.lower()}, key=_vkey)
            if other:
                out["found_in_versions"] = other
        return out

    # ------------------------------------------------------------- guide
    def guide(self, topic: str | None = None) -> dict:
        """A curated modelling rule by id or by words; without topic the list of topics."""
        rules = self.pack.get("rules", [])
        topics = [{"id": r["id"], "title": r["title"]} for r in rules]
        if not rules:
            return {"found": False, "schema_version": self.version, "topics": [],
                    "message": "this knowledge pack carries no modelling rules; a newer pack does"}
        if not topic or not topic.strip():
            return {"schema_version": self.version, "topics": topics,
                    "message": "give topic (an id or a few words) to read a rule"}
        key = topic.strip().lower()
        hit = next((r for r in rules if r["id"] == key), None)
        see_also: list[str] = []
        if hit is None:
            words = [w for w in _words(topic) if w not in STOPWORDS] or _words(topic)
            scored = []
            for r in rules:
                kw = {w for k in r["keywords"] for w in _words(k)}
                title = set(_words(r["title"]))
                body = set(_words(r["text"]))
                score = sum(3 if w in kw else 2 if w in title else 1 if w in body else 0 for w in words)
                if score:
                    scored.append((score, r["id"]))
            scored.sort(key=lambda x: (-x[0], x[1]))
            if not scored:
                return {"found": False, "schema_version": self.version, "topic": topic, "topics": topics}
            hit = next(r for r in rules if r["id"] == scored[0][1])
            see_also = [i for _, i in scored[1:4]]
        out = {"found": True, "schema_version": self.version, "id": hit["id"], "title": hit["title"],
               "text": hit["text"]}
        if hit.get("missing_paths"):
            out["missing_paths"] = hit["missing_paths"]
            out["note"] = f"these paths of the rule do not exist in schema version {self.version}"
        if see_also:
            out["see_also"] = see_also
        return out

    # ----------------------------------------------------------- changes
    def changes(self, version: str | None = None, since: str | None = None, limit: int = 60) -> dict:
        """Elements added in one schema version (default: the newest), or in all versions after 'since'."""
        limit = max(1, min(limit, 500))
        index = self.pack["changes"]["since"]
        versions = list(index.keys())
        if since:
            selected = [v for v in versions if _vkey(v) > _vkey(since.strip().lstrip("vV"))]
        elif version:
            v = version.strip().lstrip("vV")
            if v not in index:
                return {"error": f"no elements are marked @since {version}", "versions": versions}
            selected = [v]
        else:
            selected = versions[-1:]
        changelog = {c["version"]: c for c in self.pack["changes"].get("changelog", [])}
        out_versions = []
        for v in selected:
            added = []
            for decl in index[v]["elements"]:
                if decl not in self.paths_of:
                    continue
                e = self.elements[decl]
                added.append({"name": e["name"], "path": self.shortest_path(decl),
                              **({"doc": self._doc(e, "en", 160)} if e.get("doc") else {})})
            added.sort(key=lambda a: a["path"])
            entry = {"version": v, "elements_total": len(added), "elements": added[:limit],
                     "types_total": len(index[v]["types"])}
            if v in changelog:
                entry["changelog"] = changelog[v]["sections"]
                if changelog[v].get("status"):
                    entry["status"] = changelog[v]["status"]
            out_versions.append(entry)
        deprecated = []
        for decl in self.pack["changes"]["deprecated"]["elements"]:
            if decl in self.paths_of:
                e = self.elements[decl]
                d = e.get("deprecated")
                deprecated.append({"path": self.shortest_path(decl),
                                   **({"message": d} if isinstance(d, str) else {})})
        deprecated.sort(key=lambda d: d["path"])
        return {"schema_version": self.version, "versions_with_new_elements": versions,
                "changes": out_versions, "deprecated": deprecated}

    # ---------------------------------------------------------- skeleton
    def skeleton(self, include: list[str] | None = None) -> dict:
        """A minimal document: the required elements, plus the elements on the way to each 'include' path and
        their required children. Values are placeholders that fit the types; the result is a draft to validate."""
        targets, problems = [], []
        for p in include or []:
            m = self.resolve(p)
            if not m:
                problems.append({"path": p, "error": "not found"})
            elif len(m) > 1 and len({tuple(self.by_path[x]) for x in m}) > 1:
                problems.append({"path": p, "error": "ambiguous", "candidates": m[:10]})
            else:
                targets.append(m[0] if len(m) == 1 else self.shortest_path(self.by_path[m[0]][0]))
        if problems:
            return {"error": "some include paths cannot be used", "problems": problems}
        state = {"ids": 0, "values": [], "notes": []}
        lines: list[str] = []
        self._emit(ROOT, "FundsXML4", targets, 0, lines, state)
        if any("IDREF" in v.get("reason", "") for v in state["values"]) and not any(
                t.startswith(ROOT + "/AssetMasterData") for t in targets):
            state["notes"].append("the document references assets (IDREF); include "
                                  "/FundsXML4/AssetMasterData/Asset so that the references resolve")
        return {"schema_version": self.version, "include": targets, "xml": "\n".join(lines) + "\n",
                "values_total": len(state["values"]), "values": state["values"][:200],
                "notes": state["notes"],
                "message": "every value is a placeholder of the right type: replace them, then validate"}

    def _emit(self, path: str, decl: str, targets: list[str], depth: int, lines: list[str], state: dict) -> None:
        e = self.elements[decl]
        t = self.types.get(e.get("type") or "", {})
        indent = "  " * depth
        attrs = ""
        for a in t.get("attributes", []):
            if a.get("use") == "required":
                v = self._value(a.get("type"), f"{path}/@{a['name']}", state)
                attrs += f' {a["name"]}="{_xml_escape(v, True)}"'
        name = e["name"]
        etype = e.get("type") or ""
        if etype.startswith("xs:") or t.get("kind") == "simple" or t.get("text"):
            if name == "SingleFundFlag":
                parent = path.rsplit("/", 1)[0]
                v = "false" if any(x.startswith(parent + "/Subfunds") for x in targets) else "true"
                state["values"].append({"path": path, "value": v, "reason": "follows the SingleFund/Subfunds choice"})
            else:
                v = self._value(etype if (etype.startswith("xs:") or t.get("kind") == "simple") else t["text"],
                                path, state)
            lines.append(f"{indent}<{name}{attrs}>{_xml_escape(v, False)}</{name}>")
            return
        children = []
        decided: dict[tuple, str | None] = {}
        for c in t.get("children", []):
            ce = self.elements[c]
            cpath = f"{path}/{ce['name']}"
            if cpath not in self.by_path:
                continue
            on_target = any(x == cpath or x.startswith(cpath + "/") for x in targets)
            if ce.get("choice"):
                group = tuple(ce["choice"])
                if group not in decided:
                    picked = next((n for n in group if any(x == f"{path}/{n}" or x.startswith(f"{path}/{n}/")
                                                           for x in targets)), None)
                    if picked is None and ce["min"] >= 1:
                        picked = group[0]
                    decided[group] = picked
                if decided[group] != ce["name"]:
                    continue
            elif not (ce["min"] >= 1 or on_target):
                continue
            if cpath in self.recursive or depth > 40:
                state["notes"].append(f"{cpath} repeats an ancestor and was left out")
                continue
            children.append((cpath, c))
        if not children:
            lines.append(f"{indent}<{name}{attrs}/>")
            return
        lines.append(f"{indent}<{name}{attrs}>")
        for cpath, c in children:
            self._emit(cpath, c, targets, depth + 1, lines, state)
        lines.append(f"{indent}</{name}>")

    def _resolved(self, type_name: str) -> tuple[str, dict, list]:
        """Built-in base, merged facets (the derived type wins) and enumeration of a simple type."""
        facets: dict = {}
        enum: list = []
        seen = 0
        name = type_name
        while name and not name.startswith("xs:") and seen < 20:
            t = self.types.get(name, {})
            for k, v in (t.get("facets") or {}).items():
                facets.setdefault(k, v)
            if not enum and t.get("enumeration"):
                enum = t["enumeration"]
            if t.get("union"):
                name = t["union"][0]
            else:
                name = t.get("base") or t.get("builtin_base")
            seen += 1
        return name or "xs:string", facets, enum

    def _value(self, type_name: str | None, path: str, state: dict) -> str:
        type_name = type_name or "xs:string"
        if type_name in KNOWN_VALUES:
            v, reason = KNOWN_VALUES[type_name], "example code"
        else:
            base, facets, enum = self._resolved(type_name)
            if enum:
                v, reason = enum[0]["value"], f"first of {len(enum)} codes"
            elif base == "xs:ID":
                state["ids"] += 1
                v, reason = f"ID_{state['ids']}", "xs:ID, unique in the document"
            elif base in ("xs:IDREF", "xs:IDREFS"):
                v, reason = "ID_1", "IDREF to an xs:ID such as /FundsXML4/AssetMasterData/Asset/UniqueID"
            elif facets.get("pattern") and sample_from_pattern(facets["pattern"][0]) is not None:
                v, reason = sample_from_pattern(facets["pattern"][0]), "matches the pattern"
            elif base in BUILTIN_VALUES:
                v, reason = BUILTIN_VALUES[base], base
            elif base in INTEGER_TYPES or base in DECIMAL_TYPES:
                v, reason = self._number(base, facets), base
            else:
                v, reason = "TODO", "text"
                n = facets.get("length") or facets.get("minLength")
                if n and int(n) > len(v):
                    v += "X" * (int(n) - len(v))
                m = facets.get("length") or facets.get("maxLength")
                if m and int(m) < len(v):
                    v = v[: int(m)]
        state["values"].append({"path": path, "value": v, "reason": reason})
        return v

    @staticmethod
    def _number(base: str, facets: dict) -> str:
        from decimal import Decimal, InvalidOperation
        try:
            if "minInclusive" in facets:
                return format(Decimal(str(facets["minInclusive"])), "f")
            if "minExclusive" in facets:
                return format(Decimal(str(facets["minExclusive"])) + 1, "f")
        except InvalidOperation:
            pass
        return "1" if base in ("xs:positiveInteger",) else "0"


# ------------------------------------------------------------------ skeleton values

# Named types whose pattern alone gives no useful sample.
KNOWN_VALUES = {"ISOCurrencyCodeType": "EUR", "ISOCountryCodeType": "AT", "ISOLanguageCodeType": "en"}
BUILTIN_VALUES = {
    "xs:date": "2025-12-31", "xs:dateTime": "2025-12-31T00:00:00", "xs:time": "00:00:00", "xs:gYear": "2025",
    "xs:gYearMonth": "2025-12", "xs:boolean": "true", "xs:anyURI": "https://example.com", "xs:language": "en",
    "xs:duration": "P1D", "xs:base64Binary": "AA==", "xs:hexBinary": "00",
}
INTEGER_TYPES = {"xs:integer", "xs:int", "xs:long", "xs:short", "xs:byte", "xs:nonNegativeInteger",
                 "xs:positiveInteger", "xs:unsignedInt", "xs:unsignedLong", "xs:unsignedShort", "xs:unsignedByte"}
DECIMAL_TYPES = {"xs:decimal", "xs:double", "xs:float"}


def sample_from_pattern(pattern: str) -> str | None:
    """A short string matching a simple XSD pattern (first alternative, minimum repetitions), or None."""
    pos = 0

    def alternation() -> str:
        nonlocal pos
        first = sequence()
        while pos < len(pattern) and pattern[pos] == "|":
            pos += 1
            sequence()  # parsed and dropped: the first alternative is used
        return first

    def sequence() -> str:
        nonlocal pos
        out = []
        while pos < len(pattern) and pattern[pos] not in "|)":
            atom_text = atom()
            out.append(atom_text * quantifier())
        return "".join(out)

    def atom() -> str:
        nonlocal pos
        ch = pattern[pos]
        if ch == "(":
            pos += 1
            inner = alternation()
            if pos >= len(pattern) or pattern[pos] != ")":
                raise ValueError("unbalanced group")
            pos += 1
            return inner
        if ch == "[":
            end = pos + 1
            if end < len(pattern) and pattern[end] == "^":
                raise ValueError("negated class")
            first = None
            while end < len(pattern) and pattern[end] != "]":
                if pattern[end] == "\\":
                    c = {"d": "0", "w": "a", "s": " "}.get(pattern[end + 1], pattern[end + 1])
                    end += 2
                else:
                    c = pattern[end]
                    end += 1
                first = c if first is None else first
            if end >= len(pattern) or first is None:
                raise ValueError("bad class")
            pos = end + 1
            return first
        if ch == "\\":
            c = pattern[pos + 1]
            pos += 2
            return {"d": "0", "w": "a", "s": " "}.get(c, c)
        if ch in "{}?*+":
            raise ValueError("misplaced quantifier")
        pos += 1
        return "X" if ch == "." else ch

    def quantifier() -> int:
        nonlocal pos
        if pos >= len(pattern):
            return 1
        ch = pattern[pos]
        if ch in "?*":
            pos += 1
            return 0
        if ch == "+":
            pos += 1
            return 1
        if ch == "{":
            end = pattern.index("}", pos)
            n = int(pattern[pos + 1:end].split(",")[0])
            pos = end + 1
            return n
        return 1

    try:
        sample = alternation()
        if pos != len(pattern):
            return None
        return sample if re.fullmatch(pattern, sample) else None
    except (ValueError, IndexError, re.error):
        return None


def _xml_escape(text: str, attribute: bool) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace('"', "&quot;") if attribute else text
