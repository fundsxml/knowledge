"""Tests for the knowledge pack generator, against the schema in this repository.

    python3 -m unittest -v

Needs a checkout of github.com/fundsxml/schema: $FUNDSXML_SCHEMA, or ../schema or
../fundsxml_schema next to this repository. Without one the schema tests are skipped.
"""

import json
import unittest

from fundsxml_knowledge.diff import compare
from fundsxml_knowledge.pack import build_pack, parse_changelog
from fundsxml_knowledge.schemarepo import locate
from fundsxml_knowledge.xsdmodel import read_schema

try:
    REPO = locate()
except FileNotFoundError:
    REPO = None
POS = "/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position"


def build(version="test"):
    schema = read_schema(REPO / "include_files" / "FundsXML4.xsd")
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    return build_pack(schema, version, {"commit": None}, changelog)


@unittest.skipIf(REPO is None, "no FundsXML schema checkout")
class PackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = build()
        cls.decl = {}
        for path, decl in cls.pack["paths"]:
            cls.decl.setdefault(path, decl)

    def element(self, path):
        self.assertIn(path, self.decl, path)
        return self.pack["elements"][self.decl[path]]

    def fields(self, **match):
        return [f for f in self.pack["fields"] if all(f.get(k) == v for k, v in match.items())]

    def test_no_unsupported_constructs(self):
        self.assertEqual(self.pack["warnings"], [])

    def test_every_path_starts_at_the_root_and_resolves(self):
        self.assertEqual(self.pack["paths"][0], ["/FundsXML4", "FundsXML4"])
        for path, decl in self.pack["paths"]:
            self.assertTrue(path.startswith("/FundsXML4"), path)
            self.assertIn(decl, self.pack["elements"])
            self.assertEqual(path.rsplit("/", 1)[1], self.pack["elements"][decl]["name"])
        self.assertGreater(len(self.pack["paths"]), 20000)

    def test_every_type_reference_resolves(self):
        types = self.pack["types"]
        for key, e in self.pack["elements"].items():
            t = e.get("type")
            if t and not t.startswith(("xs:", "ds:")):
                self.assertIn(t, types, key)
        for key, t in types.items():
            for child in t.get("children", []):
                self.assertIn(child, self.pack["elements"], key)

    def test_element_details(self):
        e = self.element(f"{POS}/Future/InitialMargin")
        self.assertEqual(e["type"], "FundAmountType")
        self.assertEqual(e["since"], "4.2.12")
        self.assertEqual((e["min"], e["max"], e["required"]), (0, 1, False))
        self.assertIn("en", e["doc"])
        self.assertIn("de", e["doc"])

    def test_inherited_children_come_first(self):
        # FundAmountType extends a base with Amount elements
        children = self.pack["types"]["FundAmountType"]["children"]
        self.assertTrue(children)
        self.assertTrue(all(c in self.pack["elements"] for c in children))

    def test_choice_alternatives(self):
        e = self.element("/FundsXML4/Funds/Fund/SingleFund")
        self.assertEqual(e["choice"], ["SingleFund", "Subfunds"])
        self.assertFalse(e["required"])

    def test_cross_references(self):
        self.assertEqual(self.element("/FundsXML4/AssetMasterData/Asset/UniqueID")["type"], "xs:ID")
        fund = self.element("/FundsXML4/Funds/Fund")
        kinds = {i["name"]: i["kind"] for i in fund["identity"]}
        self.assertEqual(kinds, {"benchmarkID": "key", "benchmarkDynamicRef": "keyref"})

    def test_enumeration_with_values(self):
        st = self.pack["types"]["AssetTypeType"]
        self.assertEqual(st["kind"], "simple")
        self.assertIn("SC", [e["value"] for e in st["enumeration"]])
        self.assertIn("SC (Share Class", st["doc"]["en"])
        self.assertEqual(self.pack["types"]["ISOCurrencyCodeType"]["facets"]["pattern"], ["[A-Z]{3}"])

    def test_recursion_is_cut(self):
        self.assertIn("/FundsXML4/Funds/Fund/FundStaticData/Custodian/ParentCompany", self.pack["recursive_paths"])

    def test_templates_and_fields(self):
        names = {(t["template"], t["version"]) for t in self.pack["templates"]}
        for t in [("EMT", "4.3"), ("EET", "1.1.3"), ("TPT", "8.0"), ("EPT", "2.0"), ("EFT", "1.0")]:
            self.assertIn(t, names)
        (cic,) = self.fields(template="TPT", version="8.0", code="12")
        self.assertTrue(cic["path"].endswith("/Positions/Position/CICCodeOfTheInstrument"))
        (quot,) = self.fields(template="EMT", version="4.3", code="00096")
        self.assertTrue(quot["path"].endswith("/StructuredSecurity/Quotation"))
        self.assertGreater(len(self.fields(template="EET", version="1.1.3", kind="field")), 100)

    def test_eet_ranges(self):
        hits = [f for f in self.fields(template="EET", version="1.1.3", kind="range")
                if int(f["code"]) <= 31060 <= int(f["to"])]
        self.assertIn("Unadjusted_Gender_Pay_Gap", [h["label"] for h in hits])

    def test_since_index(self):
        since = self.pack["changes"]["since"]
        self.assertIn("{PositionType/Future}/InitialMargin", since["4.2.12"]["elements"])

    def test_deterministic_and_serialisable(self):
        a = json.dumps(self.pack, sort_keys=False)
        b = json.dumps(build(), sort_keys=False)
        self.assertEqual(a, b)


class ChangelogTest(unittest.TestCase):
    def test_sections(self):
        text = "# Changelog\n\n## [1.1] - Unreleased\n\n### Added\n\n- `X`\n\n### Fixed\n\n- y\n\n## [1.0] - 2026-01-01\n"
        versions = parse_changelog(text)
        self.assertEqual([v["version"] for v in versions], ["1.1", "1.0"])
        self.assertEqual(versions[0]["status"], "Unreleased")
        self.assertEqual(versions[0]["sections"], {"Added": "- `X`\n", "Fixed": "- y\n"})


class DiffTest(unittest.TestCase):
    def pack(self, version, paths, elements, changelog=""):
        return {
            "schema_version": version, "paths": paths, "elements": elements, "types": {},
            "fields": [], "changes": {"changelog": [{"version": version, "sections": {"Added": changelog}}]},
        }

    def test_added_removed_since_and_changelog(self):
        old = self.pack("1.0", [["/R", "R"], ["/R/A", "T/A"]], {"R": {"name": "R"}, "T/A": {"name": "A"}})
        new = self.pack(
            "1.1",
            [["/R", "R"], ["/R/B", "T/B"], ["/R/B/C", "U/C"], ["/R/D", "T/D"]],
            {"R": {"name": "R"}, "T/B": {"name": "B", "since": "1.1"}, "U/C": {"name": "C"},
             "T/D": {"name": "D"}},
            changelog="- `B` new",
        )
        r = compare(old, new)
        self.assertEqual([a["path"] for a in r["added"]], ["/R/B", "/R/D"])  # /R/B/C is inside /R/B
        self.assertEqual([a["path"] for a in r["removed"]], ["/R/A"])
        self.assertEqual([a["path"] for a in r["no_since"]], ["/R/D"])
        self.assertEqual({(u["change"], u["path"]) for u in r["unlisted"]}, {("added", "/R/D"), ("removed", "/R/A")})


if __name__ == "__main__":
    unittest.main()
