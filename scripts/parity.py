"""Expected answers for the parity test of a port (FreeXmlToolkit's FundsXmlKnowledge).

    python scripts/parity.py PACK [--calls OLD.json] > knowledge-parity.json

Runs every call through lookup.py on PACK. --calls reuses the call list of an earlier file; the calls below are
added when missing. A port answers each call and compares its JSON with 'result'.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fundsxml_knowledge.lookup import Knowledge, load_pack  # noqa: E402

POS = "/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position"
EXTRA = [
    ("map", {"template": "TPT", "code": "32", "version": None, "path": None}),
    ("map", {"template": "TPT", "code": "46", "version": "7.0", "path": None}),
    ("map", {"template": "tpt", "code": "a15", "version": None, "path": None}),
    ("map", {"template": None, "code": None, "version": None, "path": "Bond/Seniority"}),
    ("map", {"template": "EMT", "code": "07100", "version": None, "path": None}),
    ("map", {"template": "EET", "code": "20040", "version": "1.1.3", "path": None}),
    ("map", {"template": None, "code": None, "version": None,
             "path": "/FundsXML4/Funds/Fund/FundStaticData/InvestmentCompany/Identifiers/LEI"}),
    ("map", {"template": "EMT", "code": None, "version": None, "path": "Bond/Seniority"}),
    ("map", {"template": None, "code": None, "version": None, "path": "Asset/AssetDetails/Equity/Issuer/Name"}),
    ("map", {"template": "EMT", "code": "05115", "version": None, "path": None}),
    ("find", {"query": "gesetzliche Rückgabefrist", "lang": "de", "under": None, "limit": 10}),
    ("find", {"query": "Ruecknahmepreis", "lang": "de", "under": None, "limit": 10}),
    ("find", {"query": "redeem per half year", "lang": "en", "under": None, "limit": 10}),
    ("find", {"query": "LEI", "lang": "en", "under": None, "limit": 10}),
    ("describe", {"path": "/FundsXML4/AssetMasterData/Asset", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Asset/AssetDetails/Bond/Issuer/LEI", "attribute": None, "lang": "en"}),
    ("describe", {"path": "Fund/Identifier/LEI", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Fund/ShareClass/RedemptionAllowance/Period", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Portfolio/Position/UniqueID", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Funds/Fund/UniqueID", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Portfolio/Position/SecurityMasterData", "attribute": None, "lang": "en"}),
    ("describe", {"path": "LEI", "attribute": None, "lang": "en"}),
    ("describe", {"path": "/FundsXML4/Portfolios/Portfolio/Positions/Position/Security", "attribute": None,
                  "lang": "en"}),
    ("describe", {"path": "/FundsXML4/DirectReporting/EMT_V1_0", "attribute": None, "lang": "en"}),
    ("describe", {"path": "Fund/Foo", "attribute": None, "lang": "en"}),
    ("describe", {"path": POS + "/Prices/Price/NavPrice", "attribute": None, "lang": "en"}),
    ("guide", {"topic": None}),
    ("guide", {"topic": "look-through"}),
    ("guide", {"topic": "Dachfonds Durchschau"}),
    ("guide", {"topic": "Währung Betrag"}),
    ("guide", {"topic": "where does the ISIN of a position go"}),
    ("guide", {"topic": "xyzzy"}),
    ("changes", {"version": None, "since": None, "limit": 60}),
    ("changes", {"version": None, "since": "4.2.9", "limit": 5}),
    ("changes", {"version": "4.2.11", "since": None, "limit": 60}),
    ("changes", {"version": "9.9", "since": None, "limit": 60}),
    ("skeleton", {"include": []}),
    ("skeleton", {"include": ["/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3"]}),
    ("skeleton", {"include": ["ShareClass/Prices/Price/NavPrice",
                              "Fund/FundDynamicData/TotalAssetValues/TotalAssetValue/TotalNetAssetValue"]}),
    ("skeleton", {"include": [POS + "/TotalValue", "/FundsXML4/AssetMasterData/Asset"]}),
    ("skeleton", {"include": [POS]}),
    ("skeleton", {"include": ["/FundsXML4/Funds/Fund/Subfunds/Subfund/ShareClasses/ShareClass"]}),
    ("skeleton", {"include": ["/FundsXML4/RegulatoryReportings/IndirectReporting/TripartiteTemplateSolvencyII_V8"]}),
    ("skeleton", {"include": ["/FundsXML4/RegulatoryReportings/DirectReporting/EET1.1.3"]}),
    ("skeleton", {"include": ["Price", "NoSuchElement"]}),
]


def run(k: Knowledge, call: str, a: dict) -> dict:
    if call == "find":
        return k.find_element(a["query"], lang=a["lang"], under=a["under"], limit=a["limit"])
    if call == "describe":
        return k.describe(a["path"], attribute=a["attribute"], lang=a["lang"])
    if call == "map":
        return k.map_field(template=a["template"], code=a["code"], version=a["version"], path=a["path"])
    if call == "guide":
        return k.guide(a["topic"])
    if call == "changes":
        return k.changes(version=a["version"], since=a["since"], limit=a["limit"])
    if call == "skeleton":
        return k.skeleton(a["include"])
    return k.overview()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pack", type=Path)
    ap.add_argument("--calls", type=Path)
    args = ap.parse_args()
    k = Knowledge(load_pack(args.pack))
    calls = []
    if args.calls:
        calls = [(c["call"], c["args"]) for c in json.loads(args.calls.read_text(encoding="utf-8"))["calls"]]
    for c in EXTRA:
        if c not in calls:
            calls.append(c)
    out = {"pack": args.pack.name, "calls": [{"call": c, "args": a, "result": run(k, c, a)} for c, a in calls]}
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
