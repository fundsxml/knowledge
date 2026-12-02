"""Read the modular FundsXML schema into a small, regular object model.

Only the XSD constructs the FundsXML schema uses are modelled: named and anonymous
complex/simple types, sequence/choice (nested), complexContent extension/restriction,
simpleContent extension/restriction, attributes, element references into the
xmldsig namespace, identity constraints and assertions. Anything else is reported
as unsupported so a schema change cannot be silently ignored.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

XS = "http://www.w3.org/2001/XMLSchema"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
ALTOVA = "http://www.altova.com/xml-schema-extensions"
UNBOUNDED = -1

# Documentation languages kept in the pack. The schema carries eleven; three are
# enough for lookups and keep the pack small. Others can be added here.
LANGS = ("en", "de", "fr")


def q(local: str) -> str:
    return f"{{{XS}}}{local}"


def occurs(value: str | None, default: int = 1) -> int:
    if value is None:
        return default
    return UNBOUNDED if value == "unbounded" else int(value)


@dataclass
class Annotation:
    doc: dict[str, str] = field(default_factory=dict)
    since: str | None = None
    deprecated: str | None = None  # the deprecation note ("" when none given)
    examples: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        out: dict = {}
        if self.doc:
            out["doc"] = self.doc
        if self.since:
            out["since"] = self.since
        if self.deprecated is not None:
            out["deprecated"] = self.deprecated or True
        if self.examples:
            out["examples"] = self.examples
        return out


@dataclass
class Attribute:
    name: str
    type: str | None            # named type, or None when anonymous
    anon: "SimpleType | None"
    use: str                    # optional | required | prohibited
    default: str | None
    fixed: str | None
    ann: Annotation


@dataclass
class ElementDecl:
    name: str
    type: str | None            # named type (may be xs:* or ds:*), None when anonymous
    anon: "ComplexType | SimpleType | None"
    min: int
    max: int
    ann: Annotation
    ref: str | None = None      # for element ref="ds:..."
    nillable: bool = False
    default: str | None = None
    fixed: str | None = None
    identity: list[dict] = field(default_factory=list)  # xs:key / keyref / unique


@dataclass
class Group:
    kind: str                   # sequence | choice
    min: int
    max: int
    items: list["ElementDecl | Group"]


@dataclass
class SimpleType:
    name: str | None
    module: str
    ann: Annotation
    base: str | None = None
    enumeration: list[dict] = field(default_factory=list)  # {value, doc?}
    facets: dict[str, object] = field(default_factory=dict)
    union: list[str] = field(default_factory=list)


@dataclass
class ComplexType:
    name: str | None
    module: str
    ann: Annotation
    base: str | None = None
    derivation: str | None = None   # extension | restriction
    simple_content: bool = False    # text content of type `base`
    mixed: bool = False
    abstract: bool = False
    content: Group | None = None    # own particles (not including the base type's)
    attributes: list[Attribute] = field(default_factory=list)
    asserts: list[str] = field(default_factory=list)


@dataclass
class Schema:
    version: str
    root: ElementDecl
    complex_types: dict[str, ComplexType]
    simple_types: dict[str, SimpleType]
    modules: list[str]
    warnings: list[str]


class SchemaReader:
    def __init__(self, entry: Path):
        self.entry = entry
        self.dir = entry.parent
        self.complex_types: dict[str, ComplexType] = {}
        self.simple_types: dict[str, SimpleType] = {}
        self.global_elements: dict[str, ElementDecl] = {}
        self.modules: list[str] = []
        self.warnings: list[str] = []
        self.version = ""

    # ---------------------------------------------------------------- loading
    def read(self) -> Schema:
        self._load(self.entry)
        if "FundsXML4" not in self.global_elements:
            raise ValueError(f"{self.entry}: no global element FundsXML4")
        return Schema(
            version=self.version,
            root=self.global_elements["FundsXML4"],
            complex_types=self.complex_types,
            simple_types=self.simple_types,
            modules=self.modules,
            warnings=self.warnings,
        )

    def _load(self, path: Path) -> None:
        name = path.name
        if name in self.modules:
            return
        self.modules.append(name)
        tree = ET.parse(path)
        root = tree.getroot()
        if path == self.entry:
            self.version = root.get("version", "")
        for child in root:
            tag = child.tag
            if tag == q("include"):
                self._load(self.dir / child.get("schemaLocation"))
            elif tag == q("import"):
                continue  # xmldsig: kept opaque (element ref="ds:...")
            elif tag == q("complexType"):
                ct = self._complex_type(child, name)
                self._register(self.complex_types, ct.name, ct, name)
            elif tag == q("simpleType"):
                st = self._simple_type(child, name)
                self._register(self.simple_types, st.name, st, name)
            elif tag == q("element"):
                el = self._element(child, name)
                self.global_elements[el.name] = el
            elif tag == q("annotation") or not isinstance(tag, str):
                continue
            else:
                self.warnings.append(f"{name}: unsupported top-level {self._local(tag)}")

    def _register(self, table: dict, key: str, value, module: str) -> None:
        if key in table:
            self.warnings.append(f"{module}: type {key} declared twice (also in {table[key].module})")
        table[key] = value

    @staticmethod
    def _local(tag: str) -> str:
        return tag.split("}", 1)[-1]

    # ------------------------------------------------------------ annotations
    def _annotation(self, node: ET.Element) -> Annotation:
        ann = Annotation()
        a = node.find(q("annotation"))
        if a is None:
            return ann
        for d in a.findall(q("documentation")):
            lang = d.get(XML_LANG, "en")
            text = " ".join("".join(d.itertext()).split())
            if lang in LANGS and text and lang not in ann.doc:
                ann.doc[lang] = text
        for ai in a.findall(q("appinfo")):
            src = (ai.get("source") or "").strip()
            if src.startswith("@since"):
                ann.since = src[len("@since"):].strip()
            elif src.startswith("@deprecated"):
                ann.deprecated = src[len("@deprecated"):].strip()
            for ex in ai.iter(f"{{{ALTOVA}}}example"):
                if ex.get("value") is not None:
                    ann.examples.append(ex.get("value"))
        return ann

    # ------------------------------------------------------------- particles
    def _element(self, node: ET.Element, module: str) -> ElementDecl:
        ann = self._annotation(node)
        ref = node.get("ref")
        if ref:
            return ElementDecl(
                name=ref.split(":")[-1], type=ref, anon=None, ref=ref,
                min=occurs(node.get("minOccurs")), max=occurs(node.get("maxOccurs")), ann=ann,
            )
        anon = None
        ct = node.find(q("complexType"))
        st = node.find(q("simpleType"))
        if ct is not None:
            anon = self._complex_type(ct, module)
        elif st is not None:
            anon = self._simple_type(st, module)
        identity = []
        for kind in ("key", "keyref", "unique"):
            for ic in node.findall(q(kind)):
                sel = ic.find(q("selector"))
                identity.append({
                    "kind": kind,
                    "name": ic.get("name"),
                    "refer": ic.get("refer"),
                    "selector": sel.get("xpath") if sel is not None else None,
                    "fields": [f.get("xpath") for f in ic.findall(q("field"))],
                })
        return ElementDecl(
            name=node.get("name"),
            type=node.get("type") if anon is None else None,
            anon=anon,
            min=occurs(node.get("minOccurs")),
            max=occurs(node.get("maxOccurs")),
            ann=ann,
            nillable=node.get("nillable") == "true",
            default=node.get("default"),
            fixed=node.get("fixed"),
            identity=[{k: v for k, v in i.items() if v not in (None, [])} for i in identity],
        )

    def _group(self, node: ET.Element, module: str) -> Group:
        items: list[ElementDecl | Group] = []
        for child in node:
            if child.tag == q("element"):
                items.append(self._element(child, module))
            elif child.tag in (q("sequence"), q("choice")):
                items.append(self._group(child, module))
            elif child.tag == q("annotation") or not isinstance(child.tag, str):
                continue
            else:
                self.warnings.append(f"{module}: unsupported particle {self._local(child.tag)}")
        return Group(
            kind=self._local(node.tag),
            min=occurs(node.get("minOccurs")),
            max=occurs(node.get("maxOccurs")),
            items=items,
        )

    def _content_and_attributes(self, node: ET.Element, ct: ComplexType, module: str) -> None:
        for child in node:
            tag = child.tag
            if tag in (q("sequence"), q("choice")):
                ct.content = self._group(child, module)
            elif tag == q("attribute"):
                ct.attributes.append(self._attribute(child, module))
            elif tag == q("assert"):
                ct.asserts.append(child.get("test"))
            elif tag == q("anyAttribute"):
                continue
            elif tag in (q("annotation"), q("simpleType")) or not isinstance(tag, str):
                continue
            else:
                self.warnings.append(f"{module}: unsupported content {self._local(tag)}")

    def _attribute(self, node: ET.Element, module: str) -> Attribute:
        st = node.find(q("simpleType"))
        return Attribute(
            name=node.get("name") or node.get("ref"),
            type=node.get("type"),
            anon=self._simple_type(st, module) if st is not None else None,
            use=node.get("use", "optional"),
            default=node.get("default"),
            fixed=node.get("fixed"),
            ann=self._annotation(node),
        )

    # ----------------------------------------------------------------- types
    def _complex_type(self, node: ET.Element, module: str) -> ComplexType:
        ct = ComplexType(
            name=node.get("name"), module=module, ann=self._annotation(node),
            mixed=node.get("mixed") == "true", abstract=node.get("abstract") == "true",
        )
        cc = node.find(q("complexContent"))
        sc = node.find(q("simpleContent"))
        if cc is not None or sc is not None:
            holder = cc if cc is not None else sc
            ct.simple_content = sc is not None
            der = holder.find(q("extension"))
            if der is None:
                der = holder.find(q("restriction"))
            ct.derivation = self._local(der.tag)
            ct.base = der.get("base")
            self._content_and_attributes(der, ct, module)
            if ct.simple_content and ct.derivation == "restriction":
                self.warnings.append(f"{module}: simpleContent restriction in {ct.name} not modelled")
        else:
            self._content_and_attributes(node, ct, module)
        return ct

    def _simple_type(self, node: ET.Element, module: str) -> SimpleType:
        ann = self._annotation(node)
        name = node.get("name")
        r = node.find(q("restriction"))
        if r is not None:
            return self._simple_type_from_restriction(r, name, module, ann)
        u = node.find(q("union"))
        if u is not None:
            members = (u.get("memberTypes") or "").split()
            for inner in u.findall(q("simpleType")):
                inner_st = self._simple_type(inner, module)
                members.append(inner_st.base or "anonymous")
            return SimpleType(name=name, module=module, ann=ann, union=members)
        self.warnings.append(f"{module}: simpleType {name} has no restriction or union")
        return SimpleType(name=name, module=module, ann=ann)

    def _simple_type_from_restriction(self, r: ET.Element, name, module, ann) -> SimpleType:
        st = SimpleType(name=name, module=module, ann=ann, base=r.get("base"))
        inner = r.find(q("simpleType"))
        if inner is not None and st.base is None:
            st.base = self._simple_type(inner, module).base
        for f in r:
            if not isinstance(f.tag, str):
                continue
            local = self._local(f.tag)
            if local in ("annotation", "simpleType", "attribute", "sequence", "choice"):
                continue
            value = f.get("value")
            if local == "enumeration":
                e = {"value": value}
                fa = self._annotation(f)
                if fa.doc:
                    e["doc"] = fa.doc
                st.enumeration.append(e)
            elif local == "pattern":
                st.facets.setdefault("pattern", []).append(value)
            elif local == "assertion":
                st.facets.setdefault("assertion", []).append(f.get("test"))
            else:
                st.facets[local] = _number(value)
        return st


def _number(value: str | None):
    if value is None:
        return None
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def read_schema(entry: Path) -> Schema:
    return SchemaReader(entry).read()
