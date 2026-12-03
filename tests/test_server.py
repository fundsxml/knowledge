"""Tests for the server around the lookups: several schema versions, the rate limit, the HTTP app."""

import gzip
import json
import tempfile
import unittest
from pathlib import Path

try:
    from starlette.testclient import TestClient

    from fundsxml_knowledge.server import Packs, RateLimit, create_server, http_app
except ImportError:  # the server extra is optional
    TestClient = None

MINI = {"format_version": 1, "schema_version": "X", "source": {}, "counts": {}, "templates": [],
        "types": {"{FundsXML4}": {"kind": "complex", "anonymous": True, "children": []}},
        "elements": {"FundsXML4": {"name": "FundsXML4", "type": "{FundsXML4}", "min": 1, "max": 1}},
        "paths": [["/FundsXML4", "FundsXML4"]], "recursive_paths": [], "fields": [],
        "changes": {"since": {}, "deprecated": {"elements": [], "types": []}, "changelog": []}, "rules": []}


def write_packs(folder: Path, *versions: str) -> None:
    for v in versions:
        with gzip.open(folder / f"fundsxml-knowledge-{v}.json.gz", "wt", encoding="utf-8") as f:
            json.dump({**MINI, "schema_version": v}, f)


@unittest.skipIf(TestClient is None, "no mcp package")
class PacksTest(unittest.TestCase):
    def test_folder_defaults_to_the_newest_released_version(self):
        with tempfile.TemporaryDirectory() as d:
            write_packs(Path(d), "4.2.9", "4.2.11", "4.2.10", "4.2.12-unreleased")
            packs = Packs.from_path(Path(d))
            self.assertEqual(packs.versions, ["4.2.9", "4.2.10", "4.2.11", "4.2.12-unreleased"])
            self.assertEqual(packs.default, "4.2.11")
            self.assertEqual(packs.get(None).version, "4.2.11")
            self.assertEqual(packs.get("v4.2.9").version, "4.2.9")
            self.assertEqual(packs.get("4.2.12").version, "4.2.12-unreleased")  # asked for by its number
            self.assertIn("error", packs.get("3.0"))
            for v in packs.versions:
                packs.get(v)
            self.assertEqual(len(packs._loaded), Packs.KEEP_LOADED)


@unittest.skipIf(TestClient is None, "no mcp package")
class RateLimitTest(unittest.TestCase):
    def test_bucket_refills_at_the_rate(self):
        limit = RateLimit(None, per_minute=60, burst=2)
        self.assertEqual(limit.allow("a", 0.0), 0.0)
        self.assertEqual(limit.allow("a", 0.0), 0.0)
        self.assertAlmostEqual(limit.allow("a", 0.0), 1.0)
        self.assertEqual(limit.allow("b", 0.0), 0.0, "clients have their own bucket")
        self.assertEqual(limit.allow("a", 1.0), 0.0)


@unittest.skipIf(TestClient is None, "no mcp package")
class HttpTest(unittest.TestCase):
    HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json",
               "mcp-protocol-version": "2025-06-18"}

    def call(self, client, id_, method, params):
        return client.post("/mcp", headers=self.HEADERS,
                           json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params})

    def test_tools_health_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as d:
            write_packs(Path(d), "4.2.10", "4.2.11")
            packs = Packs.from_path(Path(d))
            app = http_app(create_server(packs), "127.0.0.1", [], per_minute=60, burst=3)
            with TestClient(app, base_url="http://127.0.0.1:8000") as client:
                health = client.get("/healthz").json()
                self.assertEqual(health["default"], "4.2.11")
                r = self.call(client, 1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                        "clientInfo": {"name": "t", "version": "1"}})
                self.assertEqual(r.status_code, 200, r.text)
                r = self.call(client, 2, "tools/call", {"name": "schema_overview",
                                                        "arguments": {"schema_version": "4.2.10"}})
                result = r.json()["result"]["structuredContent"]
                self.assertEqual(result["schema_version"], "4.2.10")
                self.assertEqual(result["available_schema_versions"], ["4.2.10", "4.2.11"])
                bad_host = client.post("/mcp", headers={**self.HEADERS, "host": "evil.example"}, json={})
                self.assertIn(bad_host.status_code, (400, 421), "DNS rebinding protection on localhost")
                r = self.call(client, 4, "tools/list", {})
                self.assertEqual(r.status_code, 429, "the burst of 3 is used up")
                self.assertIn("retry-after", r.headers)


if __name__ == "__main__":
    unittest.main()
