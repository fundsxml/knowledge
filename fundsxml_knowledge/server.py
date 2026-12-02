"""MCP server: FundsXML schema knowledge for AI agents (stdio, read-only, no network).

    python3 -m fundsxml_knowledge.server                     # newest pack in dist/
    python3 -m fundsxml_knowledge.server --pack FILE         # a given pack (.json or .json.gz)
    claude mcp add fundsxml -- /path/to/.venv/bin/python -m fundsxml_knowledge.server

Needs the `mcp` package (pip install -e '.[server]'); the lookups themselves are in lookup.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .lookup import Knowledge, default_pack

INSTRUCTIONS = """\
FundsXML is the XML standard for fund data (fund master data, NAVs and prices, portfolios, \
asset master data, transactions, and regulatory templates such as EMT, EET, TPT, EPT). These \
tools answer from the published schema itself, for one schema version. Use them before writing \
or reviewing FundsXML: find_element when you know what a value means but not where it goes, \
describe to see what is allowed at a path (type, cardinality, codes, documentation, children), \
map_field to go between a FinDatEx/regulatory datapoint and its element, modelling_guide for how \
FundsXML models references, currencies, umbrellas and look-through, changes for what is new or \
deprecated, skeleton for a minimal document to start from. Paths are element paths \
from the root (/FundsXML4/Funds/Fund/...); a unique tail such as Position/Future/InitialMargin is \
enough. Core data (funds, share classes, positions, assets) is regulation-neutral; templates under \
RegulatoryReportings are separate copies per template version. Validate documents with an XSD 1.1 \
validator; these tools do not read documents."""

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def create_server(knowledge: Knowledge) -> MCPServer:
    k = knowledge
    server = MCPServer(
        name="fundsxml",
        title="FundsXML schema knowledge",
        version=k.version,
        instructions=INSTRUCTIONS + f"\n\nSchema version served: {k.version}.",
    )

    @server.tool(annotations=READ_ONLY)
    def schema_overview() -> dict[str, Any]:
        """Schema version, top-level structure, regulatory templates with their versions and
        container paths, and the schema versions that introduced elements. Call it once to orient."""
        return k.overview()

    @server.tool(annotations=READ_ONLY)
    def find_element(query: str, lang: Literal["en", "de", "fr"] = "en", under: str | None = None,
                     limit: int = 10) -> dict[str, Any]:
        """Find elements by meaning: words in English or German are matched against element names
        and documentation (e.g. "initial margin future", "Rücknahmepreis", "LEI management company").
        Returns the canonical path of each hit, how many places it occurs in, its type, documentation,
        @since and datapoint codes. 'under' restricts to a subtree, e.g. /FundsXML4/AssetMasterData.
        Then call describe on the path you want."""
        return k.find_element(query, lang=lang, under=under, limit=limit)

    @server.tool(annotations=READ_ONLY)
    def describe(path: str, attribute: str | None = None,
                 lang: Literal["en", "de", "fr"] = "en") -> dict[str, Any]:
        """What the schema allows at one element path: type and built-in base, min/max/required,
        choice alternatives, facets and enumeration codes, documentation, @since/@deprecated,
        attributes, children (with their cardinality), key/keyref constraints, datapoints, and
        other places the same declaration is used. Give a full path from /FundsXML4 or a unique
        tail (Position/Future/InitialMargin). 'attribute' (or a trailing /@name) describes an
        attribute instead. If the path does not exist, the nearest existing path and its children
        are returned."""
        return k.describe(path, attribute=attribute, lang=lang)

    @server.tool(annotations=READ_ONLY)
    def map_field(template: str | None = None, code: str | None = None, version: str | None = None,
                  path: str | None = None) -> dict[str, Any]:
        """Map a regulatory datapoint to its element, or an element to its datapoints.
        template: EMT, EET, TPT (Solvency II), EPT (PRIIPs), EFT, KIID, EMIR; code: the datapoint
        number as in the template (TPT "12", EMT "00096", EET "20040"); version: e.g. "4.3", "8",
        "1.1.3" (default: newest in the schema). Or give path to list the datapoints of an element.
        EET indicators are documented only as code ranges of a group element: those come back as
        within_ranges."""
        return k.map_field(template=template, code=code, version=version, path=path)

    @server.tool(annotations=READ_ONLY)
    def modelling_guide(topic: str | None = None) -> dict[str, Any]:
        """How FundsXML models things that the element documentation alone does not explain: document
        structure, single fund vs umbrella, references (UniqueID/IDREF, benchmark keyref), amounts and
        currencies, look-through of target funds, core data vs regulatory templates, versions and
        @deprecated. Give a topic id or a few words (English or German); without topic the list of topics.
        Read the matching rule before designing a document or a schema change."""
        return k.guide(topic)

    @server.tool(annotations=READ_ONLY)
    def changes(version: str | None = None, since: str | None = None, limit: int = 60) -> dict[str, Any]:
        """What changed in the schema: the elements added in one version (default: the newest), or in all
        versions after 'since' (e.g. since="4.2.9"), with their paths and the CHANGELOG sections, plus the
        deprecated elements and what replaces them. Use it before upgrading documents or mappings."""
        return k.changes(version=version, since=since, limit=limit)

    @server.tool(annotations=READ_ONLY)
    def skeleton(include: list[str] | None = None) -> dict[str, Any]:
        """A minimal FundsXML document to start from: the required elements, plus every element on the way
        to each path in 'include' (full paths or unique tails, e.g.
        "/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3", "ShareClass/Prices/Price/NavPrice",
        "/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position" with
        "/FundsXML4/AssetMasterData/Asset") and their required children.
        Choices follow the include paths. Values are placeholders of the right type (listed in 'values');
        replace them and validate the result with an XSD 1.1 validator."""
        return k.skeleton(include)

    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fundsxml_knowledge.server", description=__doc__.splitlines()[0])
    ap.add_argument("--pack", type=Path, help="knowledge pack (default: $FUNDSXML_KNOWLEDGE_PACK or newest in dist/)")
    args = ap.parse_args(argv)
    try:
        knowledge = Knowledge.open(args.pack or default_pack())
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"fundsxml knowledge server: schema {knowledge.version}", file=sys.stderr)
    create_server(knowledge).run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
