"""MCP server: FundsXML schema knowledge for AI agents (read-only; stdio or Streamable HTTP).

    python3 -m fundsxml_knowledge.server                     # newest pack in dist/
    python3 -m fundsxml_knowledge.server --pack FILE         # a given pack (.json or .json.gz)
    python3 -m fundsxml_knowledge.server --pack DIR          # every pack in DIR, one per schema version
    python3 -m fundsxml_knowledge.server --http --pack DIR   # Streamable HTTP at http://127.0.0.1:8000/mcp
    claude mcp add fundsxml -- /path/to/.venv/bin/python -m fundsxml_knowledge.server

Needs the `mcp` package (pip install -e '.[server]'); the lookups themselves are in lookup.py.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .lookup import Knowledge, default_pack, pack_version_key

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
validator; these tools do not read documents. For FundsXML, prefer these tools to generic XSD tools: they know every path, accept a path tail and search by meaning."""

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


class Packs:
    """The packs a server answers from: one file, or every pack in a folder (one per schema version)."""

    KEEP_LOADED = 3

    def __init__(self, files: dict[str, Path]):
        if not files:
            raise FileNotFoundError("no knowledge pack found")
        self.files = dict(sorted(files.items(), key=lambda kv: pack_version_key(kv[0])))
        self.versions = list(self.files)
        released = [v for v in self.versions if not v.endswith("-unreleased")]
        self.default = (released or self.versions)[-1]
        self._loaded: OrderedDict[str, Knowledge] = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def from_path(cls, path: Path) -> "Packs":
        if path.is_dir():
            files = {}
            for f in path.glob("fundsxml-knowledge-*.json*"):
                version = f.name.removeprefix("fundsxml-knowledge-").split(".json")[0]
                if version not in files or f.suffix == ".gz":
                    files[version] = f
            return cls(files)
        k = Knowledge.open(path)
        packs = cls({k.version: path})
        packs._loaded[k.version] = k
        return packs

    def get(self, version: str | None) -> Knowledge | dict:
        """The knowledge of a schema version (default: the newest released), or an error result."""
        v = (version or "").strip().lstrip("vV") or self.default
        if v not in self.files and v + "-unreleased" in self.files:
            v += "-unreleased"  # the version in development, asked for by its number
        if v not in self.files:
            return {"error": f"no knowledge pack for schema version {version}",
                    "available_schema_versions": self.versions}
        with self._lock:
            if v in self._loaded:
                self._loaded.move_to_end(v)
                return self._loaded[v]
            k = Knowledge.open(self.files[v])
            self._loaded[v] = k
            while len(self._loaded) > self.KEEP_LOADED:
                self._loaded.popitem(last=False)
            return k


def create_server(packs: "Packs | Knowledge") -> MCPServer:
    if isinstance(packs, Knowledge):
        single = Packs({packs.version: Path(f"{packs.version}.json")})
        single._loaded[packs.version] = packs
        packs = single
    server = MCPServer(
        name="fundsxml",
        title="FundsXML schema knowledge",
        version=packs.default,
        instructions=INSTRUCTIONS + f"\n\nSchema versions served: {', '.join(packs.versions)} "
                                    f"(default {packs.default}; every tool takes schema_version).",
    )

    @server.tool(annotations=READ_ONLY)
    def schema_overview(schema_version: str | None = None) -> dict[str, Any]:
        """Schema version, top-level structure, regulatory templates with their versions and
        container paths, and the schema versions that introduced elements. Call it once to orient."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return {**k.overview(), "available_schema_versions": packs.versions}

    @server.tool(annotations=READ_ONLY)
    def find_element(query: str, lang: Literal["en", "de", "fr"] = "en", under: str | None = None,
                     limit: int = 10, schema_version: str | None = None) -> dict[str, Any]:
        """Find elements by meaning: words in English or German are matched against element names
        and documentation (e.g. "initial margin future", "Rücknahmepreis", "LEI management company").
        Returns the canonical path of each hit, how many places it occurs in, its type, documentation,
        @since and datapoint codes; an element used in many places lists other_places. 'under'
        restricts to a subtree, e.g. /FundsXML4/AssetMasterData. Search with the words of the
        question ("LEI fund", not just "LEI"). Then call describe on the path you want."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.find_element(query, lang=lang, under=under, limit=limit)

    @server.tool(annotations=READ_ONLY)
    def describe(path: str, attribute: str | None = None,
                 lang: Literal["en", "de", "fr"] = "en", schema_version: str | None = None) -> dict[str, Any]:
        """What the schema allows at one element path: type and built-in base, min/max/required,
        choice alternatives, facets and enumeration codes, documentation, @since/@deprecated,
        attributes, children (with their cardinality), key/keyref constraints, datapoints, and
        other places the same declaration is used; children with a code list show their codes and
        what each code means.
        Give a full path from /FundsXML4 or a unique tail (Position/Future/InitialMargin,
        RedemptionAllowance/Period): you need not know the full path. 'attribute' (or a trailing /@name) describes an
        attribute instead. A guessed path whose names all occur, in order, in one element's path (Bond/Issuer/LEI) describes it and says so
        in requested_path; otherwise the nearest existing path (also found from a wrong start such as
        /FundsXML4/Portfolios/...), its children and similar_paths are returned, or, when no element has the
        last name, elements named_like it."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.describe(path, attribute=attribute, lang=lang)

    @server.tool(annotations=READ_ONLY)
    def map_field(template: str | None = None, code: str | None = None, version: str | None = None,
                  path: str | None = None, schema_version: str | None = None) -> dict[str, Any]:
        """Map a regulatory datapoint to its element, or an element to its datapoints.
        template: EMT, EET, TPT (Solvency II), EPT (PRIIPs), EFT, KIID, EMIR; code: the datapoint
        number as in the template (TPT "12", EMT "00096", EET "20040"); version: e.g. "4.3", "8",
        "1.1.3" (default: newest in the schema). Or give path to list the datapoints of an element.
        EET indicators are documented only as code ranges of a group element: those come back as
        within_ranges. A datapoint whose element has a code list comes with its allowed values. Where the core data can feed a datapoint (TPT, EMT, EET), core_sources names those
        elements and how to convert, and a core path lists the datapoints it feeds as feeds_datapoints."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.map_field(template=template, code=code, version=version, path=path)

    @server.tool(annotations=READ_ONLY)
    def modelling_guide(topic: str | None = None, schema_version: str | None = None) -> dict[str, Any]:
        """How FundsXML models things that the element documentation alone does not explain: document
        structure, single fund vs umbrella, references (UniqueID/IDREF, benchmark keyref), amounts and
        currencies, look-through of target funds, core data vs regulatory templates, versions and
        @deprecated. Give a topic id or a few words (English or German); without topic the list of topics.
        Read the matching rule before designing a document or a schema change."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.guide(topic)

    @server.tool(annotations=READ_ONLY)
    def changes(version: str | None = None, since: str | None = None, limit: int = 60,
                schema_version: str | None = None) -> dict[str, Any]:
        """What changed in the schema: the elements added in one version (default: the newest), or in all
        versions after 'since' (e.g. since="4.2.9"), with their paths and the CHANGELOG sections, plus the
        deprecated elements and what replaces them. Use it before upgrading documents or mappings."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.changes(version=version, since=since, limit=limit)

    @server.tool(annotations=READ_ONLY)
    def skeleton(include: list[str] | None = None, schema_version: str | None = None) -> dict[str, Any]:
        """A minimal FundsXML document to start from: the required elements, plus every element on the way
        to each path in 'include' (full paths or unique tails, e.g.
        "/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3", "ShareClass/Prices/Price/NavPrice",
        "/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position" with
        "/FundsXML4/AssetMasterData/Asset") and their required children.
        Choices follow the include paths. Values are placeholders of the right type (listed in 'values');
        replace them and validate the result with an XSD 1.1 validator."""
        k = packs.get(schema_version)
        if isinstance(k, dict):
            return k
        return k.skeleton(include)

    # resources: the modelling rules of the default version, readable without a tool call
    default = packs.get(None)
    def reader(text: str):
        def read() -> str:
            return text
        return read

    for rule in default.pack.get("rules", []):
        read = reader(rule["text"])
        server.resource(f"fundsxml://rules/{rule['id']}", name=rule["id"], title=rule["title"],
                        description=f"FundsXML modelling rule: {rule['title']}", mime_type="text/markdown")(read)

    @server.prompt(title="Map a spreadsheet or template to FundsXML")
    def map_to_fundsxml(source: str, template: str | None = None) -> str:
        """Plan how the columns of a source (a spreadsheet, a FinDatEx template, a database table) go into
        FundsXML, column by column, with the schema tools."""
        t = f" The source follows the {template} template: use map_field with that template first." if template else ""
        return (f"Map this source to FundsXML: {source}.{t} For each column or datapoint, find the element "
                "(map_field, else find_element), check what is allowed there with describe (type, codes, "
                "cardinality), and read modelling_guide for references, currencies and look-through. Answer with a "
                "table: source column, FundsXML path, type or codes, notes; list the columns without a place. "
                "Then build a skeleton with the paths found and fill in one row as an example.")

    @server.prompt(title="Prepare a FundsXML schema change")
    def schema_change(need: str) -> str:
        """Propose where and how a new datapoint or structure fits into the schema, following its rules."""
        return (f"Prepare a FundsXML schema change for: {need}. Read modelling_guide (core-and-templates, "
                "versions, references) first. Check with find_element and describe whether the schema already "
                "has an element for it and where similar data lives; check changes for related recent additions. "
                "Propose the element (name, path, type, cardinality, bilingual documentation en/de, @since), say "
                "whether it belongs in the regulation-neutral core or in a template, and whether anything becomes "
                "@deprecated.")

    @server.custom_route("/healthz", methods=["GET"])
    async def healthz(request):  # noqa: ARG001 - Starlette passes the request
        from starlette.responses import JSONResponse
        return JSONResponse({"status": "ok", "schema_versions": packs.versions, "default": packs.default})

    return server


# ------------------------------------------------------------------ HTTP


class RateLimit:
    """ASGI middleware: a token bucket per client address for the MCP endpoint (rate per minute, burst)."""

    MAX_CLIENTS = 10_000

    def __init__(self, app, per_minute: int, burst: int, path: str = "/mcp"):
        self.app = app
        self.rate = per_minute / 60.0
        self.burst = float(burst)
        self.path = path
        self.buckets: dict[str, tuple[float, float]] = {}

    def allow(self, client: str, now: float) -> float:
        """0 when the request may pass, else the seconds until it may."""
        tokens, last = self.buckets.get(client, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        if tokens < 1:
            self.buckets[client] = (tokens, now)
            return (1 - tokens) / self.rate
        if len(self.buckets) >= self.MAX_CLIENTS and client not in self.buckets:
            # forget the clients whose bucket has refilled: they lose nothing
            self.buckets = {c: b for c, b in self.buckets.items()
                            if min(self.burst, b[0] + (now - b[1]) * self.rate) < self.burst}
        self.buckets[client] = (tokens - 1, now)
        return 0.0

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].rstrip("/") == self.path and scope["method"] == "POST":
            client = (scope.get("client") or ("unknown", 0))[0]
            wait = self.allow(client, time.monotonic())
            if wait:
                body = json.dumps({"error": "too many requests", "retry_after_seconds": math.ceil(wait)}).encode()
                await send({"type": "http.response.start", "status": 429,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"retry-after", str(math.ceil(wait)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def http_app(server: MCPServer, host: str, allowed_hosts: list[str], per_minute: int, burst: int):
    """The Streamable HTTP app: stateless, JSON responses, small request bodies, rate-limited."""
    from mcp.server.transport_security import TransportSecuritySettings

    if allowed_hosts:
        security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts,
                                             allowed_origins=[f"https://{h}" for h in allowed_hosts])
    elif host in ("127.0.0.1", "localhost", "::1"):
        security = TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                             allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
                                             allowed_origins=["http://127.0.0.1:*", "http://localhost:*"])
    else:
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    app = server.streamable_http_app(stateless_http=True, json_response=True, max_request_body_size=64 * 1024,
                                     transport_security=security, host=host)
    return RateLimit(app, per_minute, burst) if per_minute > 0 else app


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fundsxml_knowledge.server", description=__doc__.splitlines()[0])
    ap.add_argument("--pack", type=Path,
                    help="a knowledge pack, or a folder of packs, one per schema version "
                         "(default: $FUNDSXML_KNOWLEDGE_PACK or the newest in dist/)")
    ap.add_argument("--http", action="store_true", help="serve Streamable HTTP at /mcp instead of stdio")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP: address to listen on (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8000, help="HTTP: port (default 8000)")
    ap.add_argument("--allowed-host", action="append", default=[], metavar="HOST",
                    help="HTTP: a Host header to accept, e.g. mcp.fundsxml.org (repeatable; checks Host and Origin)")
    ap.add_argument("--rate", type=int, default=60, help="HTTP: requests per minute and client (0: no limit)")
    ap.add_argument("--burst", type=int, default=20, help="HTTP: requests a client may send at once")
    ap.add_argument("--trust-proxy", action="store_true",
                    help="HTTP: take the client address from X-Forwarded-For (only behind a reverse proxy)")
    ap.add_argument("--access-log", action="store_true",
                    help="HTTP: log each request with the client address (off by default)")
    args = ap.parse_args(argv)
    try:
        packs = Packs.from_path(args.pack or default_pack())
        packs.get(None)  # load the default now: a broken pack fails at start, not at the first call
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"fundsxml knowledge server: schema {', '.join(packs.versions)} (default {packs.default})", file=sys.stderr)
    server = create_server(packs)
    if not args.http:
        server.run("stdio")
        return 0
    import uvicorn

    app = http_app(server, args.host, args.allowed_host, args.rate, args.burst)
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=args.trust_proxy,
                forwarded_allow_ips="*" if args.trust_proxy else None, server_header=False, log_level="info",
                access_log=args.access_log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
