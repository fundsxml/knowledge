"""Tests for the lookups behind the MCP tools, against a pack built from the schema checkout."""

import asyncio
import json
import unittest

from fundsxml_knowledge.lookup import Knowledge

from .test_pack import REPO, build

try:
    from mcp import Client

    from fundsxml_knowledge.server import create_server
except ImportError:  # the server extra is optional
    Client = None

FUND = "/FundsXML4/Funds/Fund"
POS = f"{FUND}/FundDynamicData/Portfolios/Portfolio/Positions/Position"


@unittest.skipIf(REPO is None, "no FundsXML schema checkout")
class LookupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k = Knowledge(build("4.2.12"))

    def names(self, query, **kw):
        return [(r["name"], r["path"]) for r in self.k.find_element(query, **kw)["results"]]

    # ------------------------------------------------------------ find
    def test_find_by_meaning(self):
        self.assertEqual(self.names("initial margin future")[0], ("InitialMargin", f"{POS}/Future/InitialMargin"))
        top = self.names("net asset value per share", limit=3)
        self.assertIn(("NavPrice", f"{FUND}/SingleFund/ShareClasses/ShareClass/Prices/Price/NavPrice"), top)

    def test_find_german(self):
        self.assertEqual(self.names("Rücknahmepreis", lang="de")[0][0], "RedemptionPrice")

    def test_find_with_synonyms_and_umlauts(self):
        # the German documentation writes "Ruecknahme"; Rückgabefrist is not a word of the schema at all
        top = [n for n, _ in self.names("gesetzliche Rückgabefrist", lang="de", limit=3)]
        self.assertIn("NoticePeriodMonths", top)
        self.assertEqual(self.names("Rückgabefreibetrag", lang="de")[0][0], "RedemptionAllowance")
        self.assertIn("RedemptionAllowance", [n for n, _ in self.names("redeem per half year", limit=3)])
        self.assertEqual(self.names("Ruecknahmepreis", lang="de")[0][0], "RedemptionPrice")

    def test_find_lists_other_places(self):
        lei = next(r for r in self.k.find_element("LEI")["results"] if r["places"] > 100)
        self.assertIn(f"{FUND}/Identifiers/LEI", lei["other_places"])

    def test_find_groups_copies_and_restricts(self):
        r = self.k.find_element("ISIN", limit=50)["results"]
        self.assertEqual(len({(x["name"], x["path"]) for x in r}), len(r))
        only_assets = self.names("ISIN", under="/FundsXML4/AssetMasterData")
        self.assertTrue(all(p.startswith("/FundsXML4/AssetMasterData/") for _, p in only_assets))

    # -------------------------------------------------------- describe
    def test_describe_by_tail_uses_canonical_path(self):
        d = self.k.describe("Position/Future/InitialMargin")
        self.assertTrue(d["found"])
        self.assertEqual(d["path"], f"{POS}/Future/InitialMargin")
        self.assertEqual((d["kind"], d["type"], d["since"], d["required"]), ("element", "FundAmountType", "4.2.12", False))
        self.assertGreater(d["same_declaration_elsewhere"]["total"], 10)

    def test_describe_enumeration_and_choice(self):
        d = self.k.describe("ShareClass/RedemptionRestrictions/RedemptionAllowance/Period")
        self.assertEqual({e["value"] for e in d["enumeration"]}, {"CALENDAR_MONTH", "CALENDAR_HALF_YEAR", "CALENDAR_YEAR"})
        fund = self.k.describe(FUND)
        self.assertEqual([c["name"] for c in fund["children"] if c.get("choice")], ["SingleFund", "Subfunds"])
        self.assertIn("benchmarkDynamicRef", [i["name"] for i in fund["identity"]])
        optional = {c["name"]: c for c in fund["children"]}["FundStaticData"]
        self.assertEqual((optional["min"], optional["required"]), (0, False))

    def test_describe_deprecated_alternative(self):
        uk2 = "/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3/FinancialInstrument/AdditionalInformationUK2"
        children = {c["name"]: c for c in self.k.describe(uk2)["children"]}
        self.assertTrue(children["OtherSpecificInvestmentNeed"]["deprecated"])
        self.assertEqual(children["ProducesClientFacingDisclosuresUK"]["since"], "4.2.12")

    def test_describe_attribute(self):
        d = self.k.describe("AssetMasterData/Asset/Identifiers/OtherID/@ListedType")
        self.assertEqual(d["kind"], "attribute")
        self.assertIn("enumeration", d)

    def test_describe_unknown_path_points_to_nearest(self):
        d = self.k.describe("/FundsXML4/Funds/Fund/Price")
        self.assertFalse(d["found"])
        self.assertEqual(d["nearest_existing_path"], FUND)
        self.assertIn("FundDynamicData", d["children_of_nearest"])

    def test_describe_ambiguous_tail(self):
        d = self.k.describe("Price")
        self.assertTrue(d.get("ambiguous"))

    # ------------------------------------------------------- map_field
    def test_map_code_to_path(self):
        r = self.k.map_field("Solvency II", "12", "8")
        self.assertEqual(r["version"], "8.0")
        self.assertTrue(r["datapoints"][0]["path"].endswith("/Position/CICCodeOfTheInstrument"))

    def test_map_default_version_and_unknown_code(self):
        r = self.k.map_field("EMT", "07010")
        self.assertEqual(r["version"], "4.3")
        self.assertFalse(r["found"])
        self.assertEqual(r["found_in_versions"], ["1.0"])

    def test_map_field_gives_allowed_values(self):
        dp = self.k.map_field("EMT", "05115")["datapoints"][0]
        self.assertEqual([v["value"] for v in dp["values"]], ["N", "I", "O"])

    def test_describe_shows_codes_of_children(self):
        children = {c["name"]: c for c in self.k.describe("Asset")["children"]}
        self.assertEqual(children["InfrastructureInvestmentKind"]["values"], ["Project", "Corporate"])
        # AssetType restricts AssetTypeType only by length: its codes come from the base type
        self.assertIn("AC", children["AssetType"]["values"])
        codes = {e["value"]: e.get("doc", "") for e in self.k.describe("Asset/AssetType")["enumeration"]}
        self.assertEqual(len(codes), 23)
        self.assertIn("AssetDetails/Account", codes["AC"])
        self.assertEqual(children["AssetType"]["value_meanings"]["AC"], "Account")

    def test_describe_resolves_a_close_guess(self):
        # a name missing in the middle, a plural s, a wrong start: still one element, described directly
        d = self.k.describe("/FundsXML4/Asset/AssetDetails/Bond/Issuer/LEI")
        self.assertTrue(d["found"])
        self.assertEqual(d["path"], "/FundsXML4/AssetMasterData/Asset/AssetDetails/Bond/Issuer/Identifiers/LEI")
        self.assertEqual(d["requested_path"], "/FundsXML4/Asset/AssetDetails/Bond/Issuer/LEI")
        self.assertEqual(self.k.describe("Fund/Identifier/LEI")["path"], FUND + "/Identifiers/LEI")

    def test_describe_offers_similar_paths_for_a_far_guess(self):
        # Funds/Fund has no UniqueID; the nearest one, in a benchmark, is too far away to be described
        d = self.k.describe("/FundsXML4/Portfolio/Position/UniqueID")
        self.assertFalse(d["found"])
        self.assertEqual(d["similar_paths"], [FUND + "/FundDynamicData/Portfolios/Portfolio/Positions/Position/UniqueID"])
        self.assertFalse(self.k.describe(FUND + "/UniqueID")["found"])

    def test_describe_does_not_resolve_a_guess_with_a_name_the_path_lacks(self):
        # Position has no Prices: OtherPrices under Bond shares all names but one and is only offered
        d = self.k.describe(FUND + "/FundDynamicData/Portfolios/Portfolio/Positions/Position/Prices/Price/NavPrice")
        self.assertFalse(d["found"])
        self.assertIn("Bond/OtherPrices/Price/NavPrice", d["similar_paths"][0])

    def test_describe_searches_a_name_no_element_has(self):
        # Portfolios/.../Position is a tail of a declared path; no element is called Security or EMT_V1_0
        d = self.k.describe("/FundsXML4/Portfolios/Portfolio/Positions/Position/Security")
        self.assertEqual(d["nearest_existing_path"], FUND + "/FundDynamicData/Portfolios/Portfolio/Positions/Position")
        self.assertIn("UniqueID", d["children_of_nearest"])
        d = self.k.describe("/FundsXML4/DirectReporting/EMT_V1_0")
        self.assertEqual(d["nearest_existing_path"], "/FundsXML4/RegulatoryReportings/DirectReporting")
        self.assertEqual(d["named_like"][0]["name"], "EMT")
        self.assertIn("deprecated", d["named_like"][0])
        self.assertNotIn("named_like", self.k.describe("/FundsXML4/Portfolio/Position/UniqueID"))

    def test_map_eet_range(self):
        r = self.k.map_field("EET", "31060", "1.1.3")
        self.assertEqual(r["within_ranges"][0]["label"], "Unadjusted_Gender_Pay_Gap")

    def test_map_path_to_codes(self):
        p = "EMT_V4_3/FinancialInstrument/TargetMarket/ClientObjectives/OtherSpecificInvestmentNeed"
        self.assertEqual([d["code"] for d in self.k.map_field(path=p)["datapoints"]], ["05115"])

    # ------------------------------------------- guide, changes, skeleton
    def test_guide_by_id_words_and_list(self):
        self.assertIn("look-through", [t["id"] for t in self.k.guide()["topics"]])
        self.assertEqual(self.k.guide("look-through")["id"], "look-through")
        self.assertEqual(self.k.guide("Dachfonds Durchschau")["id"], "look-through")
        self.assertFalse(self.k.guide("xyzzy")["found"])

    def test_rules_name_existing_paths_only(self):
        for rule in self.k.pack["rules"]:
            self.assertNotIn("missing_paths", rule, rule["id"])
            self.assertTrue(rule["paths"], rule["id"])

    def test_sources_name_existing_paths_only(self):
        self.assertTrue(self.k.pack["sources"])
        for s in self.k.pack["sources"]:
            self.assertNotIn("missing_paths", s, s["codes"])

    def test_map_field_gives_core_sources(self):
        dp = self.k.map_field("TPT", "32")["datapoints"][0]
        self.assertEqual(dp["core_sources"][0]["paths"], ["/FundsXML4/AssetMasterData/Asset/AssetDetails/Bond/Coupon/Type"])
        issuer = self.k.map_field("TPT", "A46", version="7.0")["datapoints"][0]["core_sources"][0]["paths"]
        self.assertIn("/FundsXML4/AssetMasterData/Asset/AssetDetails/Equity/Issuer/Name", issuer)
        self.assertNotIn("core_sources", self.k.map_field("TPT", "97")["datapoints"][0])

    def test_emt_and_eet_sources(self):
        dp = self.k.map_field("EET", "20040")["datapoints"][0]
        self.assertEqual(dp["core_sources"][0]["paths"], [f"{FUND}/FundStaticData/SFDRProductType"])
        feeds = self.k.map_field(path=f"{FUND}/FundStaticData/InvestmentCompany/Identifiers/LEI")["feeds_datapoints"]
        self.assertEqual(sorted(f["template"] for f in feeds), ["EET", "EMT", "TPT"])

    def test_map_field_from_a_core_path(self):
        r = self.k.map_field(path="Bond/Seniority")
        self.assertTrue(r["found"])
        self.assertEqual(r["feeds_datapoints"][0]["codes"], ["58"])
        self.assertNotIn("feeds_datapoints", self.k.map_field(path="Bond/Seniority", template="EMT"))

    def test_changes_of_the_newest_and_since(self):
        c = self.k.changes()
        self.assertEqual(c["changes"][0]["version"], "4.2.12")
        self.assertIn(f"{POS}/Future/InitialMargin", [e["path"] for e in c["changes"][0]["elements"]])
        self.assertIn("Added", c["changes"][0]["changelog"])
        self.assertTrue(any(d["path"].endswith("AdditionalInformationUK2/OtherSpecificInvestmentNeed")
                            for d in c["deprecated"]))
        self.assertEqual([v["version"] for v in self.k.changes(since="4.2.10")["changes"]], ["4.2.11", "4.2.12"])
        self.assertIn("error", self.k.changes(version="9.9"))

    def test_skeleton_follows_includes_and_choices(self):
        r = self.k.skeleton(["/FundsXML4/Funds/Fund/Subfunds/Subfund/ShareClasses/ShareClass"])
        self.assertIn("<SingleFundFlag>false</SingleFundFlag>", r["xml"])
        self.assertIn("<Subfunds>", r["xml"])
        self.assertNotIn("<SingleFund>", r["xml"])
        r = self.k.skeleton([POS])
        self.assertTrue(any("AssetMasterData" in n for n in r["notes"]))
        self.assertEqual(self.k.skeleton(["Price"])["problems"][0]["error"], "ambiguous")
        minimal = self.k.skeleton()["xml"]
        self.assertTrue(minimal.startswith("<FundsXML4>\n  <ControlData>"))
        self.assertIn("<UniqueDocumentID>TODO</UniqueDocumentID>", minimal)

    def test_pattern_samples(self):
        from fundsxml_knowledge.lookup import sample_from_pattern
        self.assertEqual(sample_from_pattern("[A-Z]{2}[A-Z0-9]{9}[0-9]{1}"), "AAAAAAAAAAA0")
        self.assertEqual(sample_from_pattern("P[1-9][0-9]*[YMD]"), "P1Y")
        self.assertIsNone(sample_from_pattern("[^a]"))

    def test_overview(self):
        o = self.k.overview()
        self.assertEqual(o["schema_version"], "4.2.12")
        self.assertIn("RegulatoryReportings", o["top_level"])

    def test_results_are_json(self):
        for r in (self.k.find_element("price"), self.k.describe(FUND), self.k.map_field("TPT", "12")):
            json.dumps(r)


@unittest.skipIf(REPO is None or Client is None, "no schema checkout or no mcp package")
class ServerTest(unittest.TestCase):
    def test_tools_over_mcp(self):
        server = create_server(Knowledge(build("4.2.12")))

        async def run():
            async with Client(server) as c:
                names = [t.name for t in (await c.list_tools()).tools]
                r = await c.call_tool("map_field", {"template": "TPT", "code": "12"})
                resources = [str(x.uri) for x in (await c.list_resources()).resources]
                prompts = [p.name for p in (await c.list_prompts()).prompts]
                return names, r, resources, prompts

        names, r, resources, prompts = asyncio.run(run())
        self.assertIn("fundsxml://rules/look-through", resources)
        self.assertEqual(sorted(prompts), ["map_to_fundsxml", "schema_change"])
        self.assertEqual(sorted(names), ["changes", "describe", "find_element", "map_field", "modelling_guide",
                                        "schema_overview", "skeleton"])
        self.assertFalse(r.is_error)
        self.assertTrue(r.structured_content["found"])


if __name__ == "__main__":
    unittest.main()
