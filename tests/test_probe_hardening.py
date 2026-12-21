"""Regression tests for malformed server responses and registry fetch retries.

The malformed shapes mirror the probe_crash errors recorded in the
2026-12-21 snapshot:
  AttributeError: 'list' object has no attribute 'get'
  AttributeError: 'bool' object has no attribute 'get'
  AttributeError: 'int' object has no attribute 'strip'
  TypeError: unhashable type: 'dict'
  ValueError: Port could not be cast to integer value as '{HAPI_PORT}'

Run: python3 -m unittest discover -s tests -v
"""

import contextlib
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))

import probe  # noqa: E402

INIT_OK = {
    "jsonrpc": "2.0",
    "id": 1,
    "result": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "s"}},
}
CALL_ERR = {"jsonrpc": "2.0", "id": 9, "error": {"code": -32602, "message": "unknown tool"}}


def fake_rpc(tools_body, init_body=INIT_OK, call_body=CALL_ERR):
    def rpc(url, payload, sid=None, timeout=20):
        method = payload.get("method")
        if method == "initialize":
            return init_body, None, {"http_status": 200}
        if method == "tools/list":
            return tools_body, None, {"http_status": 200}
        if method == "tools/call":
            return call_body, None, {"http_status": 200}
        return {"jsonrpc": "2.0", "id": 10, "error": {"code": -32601}}, None, {"http_status": 200}

    return rpc


def tools_list(tools):
    return {"jsonrpc": "2.0", "id": 2, "result": {"tools": tools}}


class MalformedResponses(unittest.TestCase):
    def run_probe(self, tools_body, **kw):
        with (
            mock.patch.object(probe, "preflight", return_value=None),
            mock.patch.object(probe, "rpc", side_effect=fake_rpc(tools_body, **kw)),
        ):
            return probe.probe("https://example.test/mcp")

    def assert_ok(self, rec):
        self.assertEqual(rec["outcome"], "ok", rec.get("evidence"))

    def test_items_is_list(self):  # 'list' object has no attribute 'get'
        rec = self.run_probe(
            tools_list(
                [
                    {
                        "name": "a",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"p": {"type": "array", "items": [{"type": "object"}]}},
                        },
                    }
                ]
            )
        )
        self.assert_ok(rec)

    def test_items_is_null(self):
        rec = self.run_probe(
            tools_list(
                [
                    {
                        "name": "a",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"p": {"type": "array", "items": None}},
                        },
                    }
                ]
            )
        )
        self.assert_ok(rec)

    def test_input_schema_is_bool(self):  # 'bool' object has no attribute 'get'
        rec = self.run_probe(tools_list([{"name": "a", "inputSchema": True}]))
        self.assert_ok(rec)

    def test_description_is_int(self):  # 'int' object has no attribute 'strip'
        rec = self.run_probe(
            tools_list(
                [
                    {
                        "name": "a",
                        "description": 5,
                        "inputSchema": {"properties": {"p": {"description": 7}}},
                    }
                ]
            )
        )
        self.assert_ok(rec)

    def test_tool_name_is_dict(self):  # unhashable type: 'dict'
        rec = self.run_probe(tools_list([{"name": {"x": 1}}, {"name": "b"}, {"name": "b"}]))
        self.assert_ok(rec)
        self.assertEqual(rec["stats"]["duplicate_names"], 1)

    def test_tools_list_result_is_list(self):
        rec = self.run_probe({"jsonrpc": "2.0", "id": 2, "result": [{"tools": []}]})
        self.assertEqual(rec["outcome"], "protocol_error")

    def test_initialize_result_is_list(self):
        rec = self.run_probe(tools_list([]), init_body={"jsonrpc": "2.0", "id": 1, "result": [1]})
        self.assertEqual(rec["outcome"], "protocol_error")

    def test_server_info_is_bool(self):
        rec = self.run_probe(
            tools_list([]),
            init_body={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"protocolVersion": "2025-06-18", "serverInfo": False},
            },
        )
        self.assert_ok(rec)

    def test_call_content_is_string(self):
        rec = self.run_probe(
            tools_list([{"name": "a"}]),
            call_body={"jsonrpc": "2.0", "id": 9, "result": {"content": "unknown tool"}},
        )
        self.assert_ok(rec)

    def test_template_port_url(self):  # Port could not be cast to integer value as '{HAPI_PORT}'
        self.assertEqual(
            probe.probe("https://{HAPI_FQDN}:{HAPI_PORT}/mcp")["outcome"], "transport_error"
        )

    def test_invalid_ipv6_url(self):
        self.assertEqual(probe.probe("http://[bad/mcp")["outcome"], "transport_error")

    def test_normal_tools_still_counted(self):
        rec = self.run_probe(
            tools_list(
                [
                    {
                        "name": "a",
                        "description": "does a",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"p": {"description": "p", "items": {"type": "object"}}},
                            "required": ["p"],
                        },
                        "annotations": {"readOnlyHint": True},
                    }
                ]
            )
        )
        self.assert_ok(rec)
        self.assertEqual(rec["stats"]["params"], 1)
        self.assertEqual(rec["stats"]["params_documented"], 1)
        self.assertEqual(rec["stats"]["params_nested_object"], 1)
        self.assertEqual(rec["stats"]["tools_declaring_risk"], 1)


class RegistryRetry(unittest.TestCase):
    page = json.dumps({"servers": [{"server": {"name": "a"}}], "metadata": {}}).encode()

    def collect(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return list(probe.registry_servers())

    def test_retries_after_connection_reset(self):
        reset = (None, {}, b"", "transport:[Errno 104] Connection reset by peer")
        ok = (200, {"Content-Type": "application/json"}, self.page, None)
        with (
            mock.patch.object(probe, "_request", side_effect=[reset, reset, ok]) as req,
            mock.patch.object(probe.time, "sleep") as sleep,
        ):
            entries = self.collect()
        self.assertEqual(len(entries), 1)
        self.assertEqual(req.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2.0, 4.0])

    def test_gives_up_after_last_attempt(self):
        reset = (None, {}, b"", "transport:[Errno 104] Connection reset by peer")
        with (
            mock.patch.object(probe, "_request", return_value=reset) as req,
            mock.patch.object(probe.time, "sleep"),
            self.assertRaises(RuntimeError),
        ):
            self.collect()
        self.assertEqual(req.call_count, 5)

    def test_does_not_retry_client_error(self):
        with (
            mock.patch.object(probe, "_request", return_value=(404, {}, b"", "HTTP 404")) as req,
            mock.patch.object(probe.time, "sleep"),
            self.assertRaises(RuntimeError),
        ):
            self.collect()
        self.assertEqual(req.call_count, 1)


class ProbeCrashBucket(unittest.TestCase):
    def test_probe_crash_has_its_own_excluded_bucket(self):
        records = [
            {
                "server": "ok",
                "url": "u",
                "outcome": "ok",
                "checks": {"call_testable": True},
                "stats": {"est_tokens": 10, "tools": 1},
                "score": {"score": 80.0, "grade": "B"},
            },
            {
                "server": "crash",
                "url": "u",
                "outcome": "probe_crash",
                "checks": {},
                "stats": {},
                "score": {"score": None},
            },
        ]
        with tempfile.TemporaryDirectory() as d:
            with gzip.open(os.path.join(d, "2030-01-01.jsonl.gz"), "wt") as fh:
                for r in records:
                    fh.write(json.dumps(r) + "\n")
            out = os.path.join(d, "dashboard.json")
            subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "collector", "aggregate.py"),
                    "--date",
                    "2030-01-01",
                    "--dir",
                    d,
                    "--out",
                    out,
                ],
                check=True,
                capture_output=True,
            )
            with open(out) as fh:
                breakdown = json.load(fh)["totals"]["excluded_breakdown"]
        self.assertEqual(breakdown.get("probe_crash"), 1, breakdown)
        self.assertNotIn("call_not_testable", breakdown)


if __name__ == "__main__":
    unittest.main()
