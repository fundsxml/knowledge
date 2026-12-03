"""Turn the schema model into the knowledge pack (one JSON document per schema version).

Layout (format_version 1):

  types     named and anonymous types: kind, module, base, doc, enumeration, facets,
            effective attributes and child element declarations (inherited first)
  elements  element declarations, keyed "<owner type>/<name>": type, min, max,
            required, choice alternatives, doc, since, deprecated, examples
  paths     every element path of an instance document, with its declaration
  fields    FinDatEx / regulatory datapoints found in the documentation, with path
  changes   @since / @deprecated index and the CHANGELOG sections
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .xsdmodel import (
    LANGS, UNBOUNDED, Attribute, ComplexType, ElementDecl, Group, Schema, SimpleType,
)

FORMAT_VERSION = 1
RULES_DIR = Path(__file__).resolve().parent.parent / "rules"
SOURCES_DIR = Path(__file__).resolve().parent.parent / "sources"
SYNONYMS_FILE = Path(__file__).resolve().parent.parent / "synonyms.json"
_PORTFOLIO = "/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio"
# the first segment of a path in sources/*.json
SOURCE_ALIASES = {
    "Asset": "/FundsXML4/AssetMasterData/Asset",
    "Position": _PORTFOLIO + "/Positions/Position",
    "Portfolio": _PORTFOLIO,
    "Fund": "/FundsXML4/Funds/Fund",
    "ShareClass": "/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass",
    "ControlData": "/FundsXML4/ControlData",
}

# Template containers below RegulatoryReportings: element name -> (template, version).
TEMPLATE_CONTAINERS: dict[str, tuple[str, str]] = {
    "EMT": ("EMT", "1.0"),
    "EMT_V3": ("EMT", "3.0"),
    "EMT_V4": ("EMT", "4.0"),
    "EMT_V4_1": ("EMT", "4.1"),
    "EMT_V4_2": ("EMT", "4.2"),
    "EMT_V4_3": ("EMT", "4.3"),
    "EET1.0": ("EET", "1.0"),
    "EETs": ("EET", "1.0"),  # name of the EET 1.0 container in 4.2.0
    "EET1.1": ("EET", "1.1"),
    "EET1.1.1": ("EET", "1.1.1"),
    "EET1.1.2": ("EET", "1.1.2"),
    "EET1.1.3": ("EET", "1.1.3"),
    "EFTs": ("EFT", "1.0"),
    "TripartiteTemplateSolvencyII": ("TPT", "4.0"),
    "TripartiteTemplateSolvencyII_V5": ("TPT", "5.0"),
    "TripartiteTemplateSolvencyII_V6": ("TPT", "6.0"),
    "TripartiteTemplateSolvencyII_V7": ("TPT", "7.0"),
    "TripartiteTemplateSolvencyII_V8": ("TPT", "8.0"),
    "PRIIPS": ("EPT", "1.1"),
    "PRIIPS_V20": ("EPT", "2.0"),
    "EPT_V20": ("EPT", "2.0"),  # earlier name of the EPT 2.0 container
    "KIIDs": ("KIID", ""),
    "PRIIPsKIDs": ("PRIIPs-KID", ""),
    "EMIR": ("EMIR", ""),
}
TEMPLATE_PARENTS = ("DirectReporting", "IndirectReporting")

# Datapoint numbers at the start of the English documentation:
#   "00010 EMT V4 …", "00020_EET_Producer_Name", "10001_CEPT_Version", "20590",
#   "97_SCR_mrkt_IR_up_weight_over_NAV", "A97 - Capital requirement …", "14 Reference to …"
# Five-digit codes belong to EMT, EET, EFT and EPT; short codes to TPT, KIID and EMIR.
FIELD_RE = {
    "long": re.compile(r"^(?P<code>\d{5,6})(?:(?:_|\s+-\s+|:\s*|\s+)(?P<label>\S.*))?$"),
    "short": re.compile(r"^(?P<code>[A-Z]?\d{1,3}[a-z]?)(?:_|\s+-\s+|:\s*|\s+)(?P<label>\S.*)$"),
}
SHORT_CODES = {"TPT", "KIID", "EMIR"}
# A group element documented with the datapoints it covers: "10000 - 10040",
# "Unadjusted_Gender_Pay_Gap (31050 - 31080)". The single datapoints of such a group
# are not named in the schema.
RANGE_RE = re.compile(r"\b(?P<from>\d{5,6})\s*-\s*(?P<to>\d{5,6})\b")


def occ(n: int) -> int | str:
    return "unbounded" if n == UNBOUNDED else n


@dataclass
class _Child:
    decl_id: str
    decl: ElementDecl
    required: bool
    choice: list[str] | None


class PackBuilder:
    def __init__(self, schema: Schema):
        self.s = schema
        self.types: dict[str, dict] = {}
        self.elements: dict[str, dict] = {}
        self._children_cache: dict[str, list[_Child]] = {}
        self._anon_key: dict[int, str] = {}
        self.warnings: list[str] = list(schema.warnings)

    # ----------------------------------------------------------------- types
    def type_key(self, decl: ElementDecl, decl_id: str) -> str | None:
        if decl.anon is not None:
            key = self._anon_key.get(id(decl.anon))
            if key is None:
                key = "{" + decl_id + "}"
                self._anon_key[id(decl.anon)] = key
                self._add_type(key, decl.anon, anonymous=True)
            return key
        return decl.type

    def _add_type(self, key: str, t: ComplexType | SimpleType, anonymous: bool = False) -> None:
        if key in self.types:
            return
        if isinstance(t, SimpleType):
            self.types[key] = self._simple_json(t, anonymous)
            return
        entry: dict = {"kind": "complex", "module": t.module}
        if anonymous:
            entry["anonymous"] = True
        if t.base:
            entry["base"] = t.base
            entry["derivation"] = t.derivation
        if t.simple_content:
            entry["text"] = self._text_type(t)
        if t.mixed:
            entry["mixed"] = True
        entry.update(t.ann.to_json())
        self.types[key] = entry  # registered before children: recursion terminates
        entry["attributes"] = [self._attr_json(a, key) for a in self._effective_attributes(t)]
        entry["children"] = [c.decl_id for c in self.children(key, t)]
        if t.asserts:
            entry["asserts"] = t.asserts
        if not entry["attributes"]:
            del entry["attributes"]

    def _text_type(self, t: ComplexType) -> str | None:
        seen = set()
        while t is not None and t.simple_content and t.base in self.s.complex_types:
            if t.base in seen:
                break
            seen.add(t.base)
            t = self.s.complex_types[t.base]
        return t.base if t is not None else None

    def _simple_json(self, st: SimpleType, anonymous: bool = False) -> dict:
        out: dict = {"kind": "simple", "module": st.module}
        if anonymous:
            out["anonymous"] = True
        if st.base:
            out["base"] = st.base
            builtin = self.builtin_base(st.base)
            if builtin and builtin != st.base:
                out["builtin_base"] = builtin
        if st.union:
            out["union"] = st.union
        if st.facets:
            out["facets"] = st.facets
        enumeration = st.enumeration or self.inherited_enumeration(st.base)
        if enumeration:
            out["enumeration"] = enumeration
        out.update(st.ann.to_json())
        return out

    def inherited_enumeration(self, name: str | None) -> list[dict]:
        """The codes of the nearest base type that has some: a restriction without its own enumeration keeps
        the codes of its base (AssetType restricts AssetTypeType only by length)."""
        seen = set()
        while name and name in self.s.simple_types and name not in seen:
            seen.add(name)
            st = self.s.simple_types[name]
            if st.enumeration:
                return st.enumeration
            name = st.base
        return []

    def builtin_base(self, name: str | None) -> str | None:
        seen = set()
        while name and not name.startswith("xs:"):
            if name in seen or name not in self.s.simple_types:
                return None
            seen.add(name)
            name = self.s.simple_types[name].base
        return name

    def _effective_attributes(self, t: ComplexType) -> list[Attribute]:
        chain = []
        seen = set()
        cur = t
        while cur is not None:
            chain.append(cur)
            if cur.derivation != "extension" or cur.base not in self.s.complex_types or cur.base in seen:
                break
            seen.add(cur.base)
            cur = self.s.complex_types[cur.base]
        attrs: dict[str, Attribute] = {}
        for c in reversed(chain):
            for a in c.attributes:
                attrs[a.name] = a
        return list(attrs.values())

    def _attr_json(self, a: Attribute, owner: str) -> dict:
        out: dict = {"name": a.name, "use": a.use}
        if a.anon is not None:
            key = "{" + owner + "/@" + a.name + "}"
            self.types.setdefault(key, self._simple_json(a.anon, anonymous=True))
            out["type"] = key
        elif a.type:
            out["type"] = a.type
        if a.default is not None:
            out["default"] = a.default
        if a.fixed is not None:
            out["fixed"] = a.fixed
        out.update(a.ann.to_json())
        return out

    # ------------------------------------------------------------- children
    def children(self, key: str, t: ComplexType) -> list[_Child]:
        if key in self._children_cache:
            return self._children_cache[key]
        out: list[_Child] = []
        if t.derivation == "extension" and t.base in self.s.complex_types:
            out.extend(self.children(t.base, self.s.complex_types[t.base]))
        if t.content is not None:
            self._walk(t.content, key, True, None, out, t.module)
        self._children_cache[key] = out
        return out

    def _walk(self, g: Group, owner: str, required: bool, choice, out: list[_Child], module: str) -> None:
        required = required and g.min > 0
        alternatives = None
        if g.kind == "choice" and len(g.items) > 1:
            alternatives = [self._first_name(i) for i in g.items]
            required = False
        for item in g.items:
            if isinstance(item, Group):
                self._walk(item, owner, required, alternatives or choice, out, module)
                continue
            decl_id = f"{owner}/{item.name}"
            n = 1
            while decl_id in self.elements:  # same name in two choice branches
                n += 1
                decl_id = f"{owner}/{item.name}[{n}]"
            out.append(_Child(decl_id, item, required and item.min > 0, alternatives or choice))
            self._add_element(decl_id, item, required and item.min > 0, alternatives or choice, module)

    @staticmethod
    def _first_name(item) -> str:
        while isinstance(item, Group):
            if not item.items:
                return "(empty)"
            item = item.items[0]
        return item.name

    def _add_element(self, decl_id: str, d: ElementDecl, required: bool, choice, module: str) -> None:
        entry: dict = {"name": d.name, "module": module}
        tk = self.type_key(d, decl_id)
        if tk:
            entry["type"] = tk
        entry["min"] = d.min
        entry["max"] = occ(d.max)
        entry["required"] = required
        if choice:
            entry["choice"] = choice
        for attr in ("default", "fixed"):
            if getattr(d, attr) is not None:
                entry[attr] = getattr(d, attr)
        if d.nillable:
            entry["nillable"] = True
        if d.identity:
            entry["identity"] = d.identity
        entry.update(d.ann.to_json())
        self.elements[decl_id] = entry
        if tk and not d.anon and tk in self.s.complex_types:
            self._add_type(tk, self.s.complex_types[tk])
        elif tk and not d.anon and tk in self.s.simple_types:
            self._add_type(tk, self.s.simple_types[tk])

    # ----------------------------------------------------------------- paths
    def build_paths(self) -> tuple[list[list], list[str]]:
        root = self.s.root
        root_id = "FundsXML4"
        self._add_element(root_id, root, True, None, "FundsXML4.xsd")
        paths: list[list] = []
        recursive: list[str] = []
        stack: list[str] = []

        def expand(path: str, decl_id: str, decl: ElementDecl) -> None:
            paths.append([path, decl_id])
            tk = self.elements[decl_id].get("type")
            t = decl.anon if isinstance(decl.anon, ComplexType) else self.s.complex_types.get(tk)
            if t is None:
                return
            if tk in stack:
                recursive.append(path)
                return
            stack.append(tk)
            for c in self.children(tk, t):
                expand(f"{path}/{c.decl.name}", c.decl_id, c.decl)
            stack.pop()

        expand("/FundsXML4", root_id, root)
        # make sure all named types are present, also those only reachable by base
        for name, t in self.s.complex_types.items():
            self._add_type(name, t)
        for name, t in self.s.simple_types.items():
            self._add_type(name, t)
        return paths, recursive

    # ---------------------------------------------------------------- fields
    def build_fields(self, paths: list[list]) -> tuple[list[dict], list[dict]]:
        fields: list[dict] = []
        templates: dict[tuple, dict] = {}
        for path, decl_id in paths:
            parts = path.split("/")
            container = None
            for i, p in enumerate(parts):
                if p in TEMPLATE_PARENTS and i + 1 < len(parts):
                    container = i + 1
                    break
            if container is None:
                continue
            cname = parts[container]
            if cname not in TEMPLATE_CONTAINERS:
                self.warnings.append(f"unknown template container {cname}")
                continue
            template, version = TEMPLATE_CONTAINERS[cname]
            tkey = (template, version)
            if tkey not in templates:
                templates[tkey] = {
                    "template": template, "version": version,
                    "container": "/".join(parts[: container + 1]), "fields": 0,
                }
            if len(parts) == container + 1:
                continue
            doc = self.elements[decl_id].get("doc", {}).get("en", "")
            base = {"template": template, "version": version}
            m = FIELD_RE["short" if template in SHORT_CODES else "long"].match(doc)
            if m and not RANGE_RE.match(doc):
                fields.append({**base, "kind": "field", "code": m.group("code"),
                               "label": (m.group("label") or "")[:200], "path": path})
                templates[tkey]["fields"] += 1
                continue
            r = RANGE_RE.search(doc)
            if r and template not in SHORT_CODES:
                fields.append({**base, "kind": "range", "code": r.group("from"), "to": r.group("to"),
                               "label": RANGE_RE.sub("", doc).strip(" ()-")[:200], "path": path})
                templates[tkey]["ranges"] = templates[tkey].get("ranges", 0) + 1
        return fields, sorted(templates.values(), key=lambda t: (t["template"], _vkey(t["version"])))


def _vkey(v: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"[._]", v)] if v else []


# --------------------------------------------------------------- changelog
def parse_changelog(text: str) -> list[dict]:
    versions: list[dict] = []
    cur = None
    section = None
    for line in text.splitlines():
        m = re.match(r"^## \[(?P<v>[^\]]+)\]\s*(?:-\s*(?P<d>.*))?$", line)
        if m:
            cur = {"version": m.group("v"), "status": (m.group("d") or "").strip(), "sections": {}}
            versions.append(cur)
            section = None
            continue
        m = re.match(r"^### (.+)$", line)
        if m and cur is not None:
            section = m.group(1).strip()
            cur["sections"][section] = ""
            continue
        if cur is not None and section is not None:
            cur["sections"][section] += line + "\n"
    for v in versions:
        v["sections"] = {k: s.strip() + "\n" for k, s in v["sections"].items() if s.strip()}
    return versions


def since_index(types: dict, elements: dict) -> dict:
    since: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"elements": [], "types": []})
    deprecated = {"elements": [], "types": []}
    for k, e in elements.items():
        if "since" in e:
            since[e["since"]]["elements"].append(k)
        if "deprecated" in e:
            deprecated["elements"].append(k)
    for k, t in types.items():
        if "since" in t:
            since[t["since"]]["types"].append(k)
        if "deprecated" in t:
            deprecated["types"].append(k)
    ordered = {v: since[v] for v in sorted(since, key=_vkey)}
    return {"since": ordered, "deprecated": deprecated}


RULE_PATH_RE = re.compile(r"`(/FundsXML4(?:/[A-Za-z0-9_.\-]+)*)`")


def load_rules(folder: Path) -> list[dict]:
    """Curated modelling rules: rules/<id>.md with a front matter of title and keywords, then Markdown."""
    rules = []
    for f in sorted(folder.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        meta: dict[str, str] = {}
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if m:
            for line in m.group(1).splitlines():
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip()
            text = text[m.end():]
        rules.append({
            "id": f.stem,
            "title": meta.get("title", f.stem),
            "keywords": [k.strip() for k in meta.get("keywords", "").split(",") if k.strip()],
            "text": text.strip() + "\n",
            "paths": sorted(set(RULE_PATH_RE.findall(text))),
        })
    return rules


def load_sources(folder: Path) -> list[dict]:
    """Curated core sources of template datapoints: sources/<template>.json."""
    out = []
    for f in sorted(folder.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for s in data["sources"]:
            for p in s["paths"]:
                if p.partition("/")[0] not in SOURCE_ALIASES:
                    raise ValueError(f"{f.name}: {p} does not start with one of {sorted(SOURCE_ALIASES)}")
            out.append({"template": data["template"], "codes": s["codes"], "paths": s["paths"], "how": s["how"]})
    return out


def load_synonyms(file: Path) -> dict[str, list[str]]:
    """Curated search synonyms: synonyms.json, word -> words of the schema."""
    data = json.loads(file.read_text(encoding="utf-8"))["synonyms"]
    for k, vs in data.items():
        for w in [k, *vs]:
            if not re.fullmatch(r"[0-9a-z]+", w):
                raise ValueError(f"{file.name}: '{w}' is not one lower-case word without umlauts")
    return dict(sorted(data.items()))


def _sources_for(sources: list[dict], known: list[str]) -> list[dict]:
    """The sources with their paths made full (* is one element) for this schema version."""
    out = []
    for s in sources:
        full, missing = [], []
        for p in s["paths"]:
            head, _, tail = p.partition("/")
            pattern = re.compile("^" + re.escape(SOURCE_ALIASES[head] + "/" + tail).replace(r"\*", "[^/]+") + "$")
            hits = [k for k in known if pattern.match(k)]
            full += [h for h in hits if h not in full]
            if not hits:
                missing.append(p)
        if not full:
            continue
        entry = {"template": s["template"], "codes": s["codes"], "paths": full, "how": s["how"]}
        if missing:
            entry["missing_paths"] = missing
        out.append(entry)
    return out


def build_pack(schema: Schema, version: str, source: dict, changelog_text: str | None,
               rules: list[dict] | None = None, sources: list[dict] | None = None,
               synonyms: dict[str, list[str]] | None = None) -> dict:
    b = PackBuilder(schema)
    paths, recursive = b.build_paths()
    fields, templates = b.build_fields(paths)
    changes = since_index(b.types, b.elements)
    if changelog_text:
        changes["changelog"] = parse_changelog(changelog_text)
    return {
        "format": "fundsxml-knowledge",
        "format_version": FORMAT_VERSION,
        "schema_version": version,
        "schema_version_attribute": schema.version,
        "source": source,
        "langs": list(LANGS),
        "modules": schema.modules,
        "counts": {
            "types": len(b.types), "elements": len(b.elements), "paths": len(paths),
            "fields": len(fields),
        },
        "templates": templates,
        "types": dict(sorted(b.types.items())),
        "elements": dict(sorted(b.elements.items())),
        "paths": paths,
        "recursive_paths": recursive,
        "fields": fields,
        "changes": changes,
        "rules": _rules_for(rules if rules is not None else load_rules(RULES_DIR), {p for p, _ in paths}),
        "sources": _sources_for(sources if sources is not None else load_sources(SOURCES_DIR),
                                sorted({p for p, _ in paths})),
        "synonyms": synonyms if synonyms is not None else load_synonyms(SYNONYMS_FILE),
        "warnings": sorted(set(b.warnings)),
    }


def _rules_for(rules: list[dict], known: set[str]) -> list[dict]:
    """The rules with the paths they name that this schema version does not have."""
    out = []
    for r in rules:
        r = dict(r)
        missing = [p for p in r["paths"] if p not in known]
        if missing:
            r["missing_paths"] = missing
        out.append(r)
    return out
