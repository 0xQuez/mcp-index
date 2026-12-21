"""Tests for the response classifier and for scoring edge cases.

The classifier decides what a server's answer to one invalid tools/call means:
  error_object       JSON-RPC error object (spec compliant)
  result_iserror     HTTP 200 with result.isError = true
  result_text_error  error words in result.content, isError unset
  silent_success     no error signal at all (a false success)
  auth_on_call       401/403 on the call: a security boundary, not a defect
plus the probe outcomes for servers that never get that far (auth, timeout, network).

Run: python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))

import probe  # noqa: E402
import scoring  # noqa: E402

INIT_OK = {
    "jsonrpc": "2.0",
    "id": 1,
    "result": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "s"}},
}
TOOL = {
    "name": "a",
    "description": "does a",
    "inputSchema": {
        "type": "object",
        "properties": {"p": {"type": "string", "description": "p"}},
        "required": ["p"],
    },
    "annotations": {"readOnlyHint": True},
}
TOOLS_OK = {"jsonrpc": "2.0", "id": 2, "result": {"tools": [TOOL]}}
METHOD_ERR = {"jsonrpc": "2.0", "id": 10, "error": {"code": -32601, "message": "nope"}}


def run_probe(
    call_body,
    call_meta=None,
    init=(INIT_OK, {"http_status": 200}),
    tools=TOOLS_OK,
    method_body=METHOD_ERR,
):
    """Run probe() with the network replaced by canned responses."""

    def rpc(url, payload, sid=None, timeout=20):
        method = payload.get("method")
        if method == "initialize":
            return init[0], None, init[1]
        if method == "tools/list":
            return tools, None, {"http_status": 200}
        if method == "tools/call":
            return call_body, None, call_meta or {"http_status": 200}
        if method == "mcp-index/does-not-exist":
            return method_body, None, {"http_status": 200}
        return None, None, {"http_status": 200}  # notifications/initialized

    with (
        mock.patch.object(probe, "preflight", return_value=None),
        mock.patch.object(probe, "rpc", side_effect=rpc),
    ):
        return probe.probe("https://example.test/mcp")


def text_result(text, **extra):
    return {
        "jsonrpc": "2.0",
        "id": 9,
        "result": {"content": [{"type": "text", "text": text}], **extra},
    }


class UnknownToolClassifier(unittest.TestCase):
    def mode(self, rec):
        self.assertEqual(rec["outcome"], "ok", rec.get("evidence"))
        return rec["checks"]["unknown_tool_mode"]

    def test_json_rpc_error_object(self):
        rec = run_probe(
            {"jsonrpc": "2.0", "id": 9, "error": {"code": -32602, "message": "Unknown tool"}}
        )
        self.assertEqual(self.mode(rec), "error_object")
        self.assertEqual(rec["checks"]["unknown_tool_code"], -32602)
        self.assertTrue(rec["checks"]["unknown_tool_errors"])
        self.assertTrue(rec["checks"]["call_testable"])

    def test_result_is_error_flag(self):
        rec = run_probe(text_result("Unknown tool", isError=True))
        self.assertEqual(self.mode(rec), "result_iserror")
        self.assertTrue(rec["checks"]["call_testable"])

    def test_text_only_error(self):
        for text in (
            "Unknown tool: __mcp_index_nonexistent__",
            "Tool not found",
            "Invalid request",
        ):
            with self.subTest(text=text):
                rec = run_probe(text_result(text))
                self.assertEqual(self.mode(rec), "result_text_error")
                self.assertTrue(rec["checks"]["unknown_tool_errors"])
                # Text-only errors are testable, so the server stays in the verified set.
                self.assertTrue(rec["checks"]["call_testable"])

    def test_silent_success(self):
        for text in ("", "Done.", "Here are your results"):
            with self.subTest(text=text):
                rec = run_probe(text_result(text))
                self.assertEqual(self.mode(rec), "silent_success")
                self.assertTrue(rec["checks"]["unknown_tool_silent"])
                self.assertFalse(rec["checks"]["unknown_tool_errors"])
                self.assertTrue(rec["checks"]["call_testable"])

    def test_auth_on_call_is_not_a_defect(self):
        for status in (401, 403):
            with self.subTest(status=status):
                rec = run_probe(
                    None, call_meta={"transport": f"HTTP {status}", "http_status": status}
                )
                self.assertEqual(self.mode(rec), "auth_on_call")
                self.assertFalse(rec["checks"]["call_testable"])

    def test_other_http_status_on_call_is_not_testable(self):
        rec = run_probe(None, call_meta={"transport": "HTTP 500", "http_status": 500})
        self.assertEqual(self.mode(rec), "http_500")
        self.assertFalse(rec["checks"]["call_testable"])

    def test_no_response_on_call(self):
        rec = run_probe(None, call_meta={"transport": "timeout"})
        self.assertEqual(self.mode(rec), "no_response")
        self.assertFalse(rec["checks"]["call_testable"])

    def test_unknown_method_check(self):
        ok = run_probe({"jsonrpc": "2.0", "id": 9, "error": {"code": -32601}})
        self.assertTrue(ok["checks"]["unknown_method_errors"])
        self.assertEqual(ok["checks"]["unknown_method_code"], -32601)
        bad = run_probe(
            {"jsonrpc": "2.0", "id": 9, "error": {"code": -32601}},
            method_body={"jsonrpc": "2.0", "id": 10, "result": {}},
        )
        self.assertFalse(bad["checks"]["unknown_method_errors"])


class RefineModeFromEvidence(unittest.TestCase):
    """publish.py re-derives modes from stored evidence when a rule changes."""

    def test_stored_silent_with_error_text_becomes_text_error(self):
        rec = {
            "checks": {"unknown_tool_mode": "silent_success"},
            "evidence": {
                "unknown_tool": {"body": "{'result': {'content': [{'text': 'Unknown tool'}]}}"}
            },
        }
        probe.refine_mode(rec)
        self.assertEqual(rec["checks"]["unknown_tool_mode"], "result_text_error")
        self.assertTrue(rec["checks"]["unknown_tool_errors"])

    def test_stored_silent_without_error_text_stays_silent(self):
        rec = {
            "checks": {"unknown_tool_mode": "silent_success"},
            "evidence": {"unknown_tool": {"body": "{'result': {'content': []}}"}},
        }
        probe.refine_mode(rec)
        self.assertEqual(rec["checks"]["unknown_tool_mode"], "silent_success")
        self.assertTrue(rec["checks"]["unknown_tool_silent"])


class ProbeOutcomes(unittest.TestCase):
    def outcome(self, body, meta):
        return run_probe(None, init=(body, meta))["outcome"]

    def test_auth_gated_on_initialize(self):
        for status in (401, 403):
            with self.subTest(status=status):
                self.assertEqual(
                    self.outcome(None, {"transport": f"HTTP {status}", "http_status": status}),
                    "auth_required",
                )

    def test_not_found(self):
        self.assertEqual(
            self.outcome(None, {"transport": "HTTP 404", "http_status": 404}), "not_found"
        )

    def test_timeout(self):
        self.assertEqual(self.outcome(None, {"transport": "timeout"}), "timeout")

    def test_network_errors(self):
        cases = {
            "dns_error": "dns_error",
            "tls_error": "tls_error",
            "transport:[Errno 104] Connection reset by peer": "transport_error",
        }
        for transport, expected in cases.items():
            with self.subTest(transport=transport):
                self.assertEqual(self.outcome(None, {"transport": transport}), expected)

    def test_unparseable_body(self):
        self.assertEqual(self.outcome("UNPARSEABLE", {"http_status": 200}), "invalid_body")

    def test_protocol_error_on_initialize(self):
        body = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32600}}
        self.assertEqual(self.outcome(body, {"http_status": 200}), "protocol_error")

    def test_preflight_failure_short_circuits(self):
        with mock.patch.object(probe, "preflight", return_value="dns_error"):
            rec = probe.probe("https://does-not-exist.invalid/mcp")
        self.assertEqual(rec["outcome"], "dns_error")
        self.assertEqual(rec["evidence"]["preflight"]["result"], "dns_error")


def record(
    mode="error_object",
    method_errors=True,
    tools=2,
    params=4,
    documented=4,
    risk=2,
    outcome="ok",
    call_testable=True,
):
    return {
        "outcome": outcome,
        "checks": {
            "tools_list": outcome == "ok",
            "call_testable": call_testable,
            "unknown_tool_mode": mode,
            "unknown_method_errors": method_errors,
        },
        "stats": {
            "tools": tools,
            "object_schemas": tools,
            "required_ok": tools,
            "params": params,
            "params_documented": documented,
            "tools_declaring_risk": risk,
        },
    }


class Scoring(unittest.TestCase):
    def test_perfect_server_scores_100(self):
        s = scoring.score(record())
        self.assertEqual(s["score"], 100.0)
        self.assertEqual(s["grade"], "A")
        self.assertEqual(s["rule_version"], scoring.RULE_VERSION)

    def test_conformance_levels(self):
        # Conformance = 60% for the unknown-tool answer + 40% for the unknown-method error.
        expected = {
            "error_object": 0.6,
            "result_iserror": 0.3,
            "result_text_error": 0.15,
            "silent_success": 0.0,
        }
        for mode, value in expected.items():
            with self.subTest(mode=mode):
                parts = scoring.subscores(record(mode=mode, method_errors=False))
                self.assertAlmostEqual(parts["conformance"]["value"], value)
                parts = scoring.subscores(record(mode=mode, method_errors=True))
                self.assertAlmostEqual(parts["conformance"]["value"], value + 0.4)

    def test_untestable_call_drops_conformance_weight(self):
        s = scoring.score(record(call_testable=False))
        self.assertIsNone(s["components"]["conformance"]["value"])
        self.assertNotIn("conformance", s["weights_applied"])
        # documentation, safety and schema are perfect, so the score stays 100.
        self.assertEqual(s["score"], 100.0)

    def test_unreachable_server_is_unknown_not_zero(self):
        for outcome in ("auth_required", "timeout", "dns_error", "protocol_error"):
            with self.subTest(outcome=outcome):
                s = scoring.score(record(outcome=outcome))
                self.assertIsNone(s["score"])
                self.assertIsNone(s["grade"])
                self.assertEqual(s["reason"], outcome)
                self.assertEqual(s["weights_applied"], {})

    def test_zero_tools_renormalises_weights(self):
        # No tools: schema, documentation and safety have no inputs, so only conformance counts.
        s = scoring.score(record(mode="result_iserror", tools=0, params=0, documented=0, risk=0))
        self.assertEqual(s["weights_applied"], {"conformance": 35})
        self.assertEqual(sorted(s["weights_skipped"]), ["documentation", "safety", "schema"])
        self.assertEqual(s["score"], 70.0)  # 0.3 + 0.4 = 0.7

    def test_tools_without_params_skip_documentation_only(self):
        s = scoring.score(record(params=0, documented=0))
        self.assertIn("documentation", s["weights_skipped"])
        self.assertEqual(s["weights_applied"], {"conformance": 35, "safety": 25, "schema": 5})
        self.assertEqual(s["score"], 100.0)

    def test_documentation_ratio_is_clamped(self):
        parts = scoring.subscores(record(params=2, documented=5))
        self.assertEqual(parts["documentation"]["value"], 1.0)

    def test_partial_documentation_and_safety(self):
        # conformance 1.0*35 + documentation 0.5*35 + safety 0.5*25 + schema 1.0*5 = 70
        s = scoring.score(record(params=4, documented=2, risk=1))
        self.assertEqual(s["score"], 70.0)
        self.assertEqual(s["grade"], "C")

    def test_grade_boundaries(self):
        cases = {
            100: "A",
            90: "A",
            89.9: "B",
            80: "B",
            79.9: "C",
            70: "C",
            69.9: "D",
            55: "D",
            54.9: "F",
            0: "F",
            None: None,
        }
        for value, grade in cases.items():
            with self.subTest(score=value):
                self.assertEqual(scoring.grade_for(value), grade)

    def test_weights_sum_to_100_and_reachability_is_a_gate(self):
        self.assertEqual(sum(scoring.WEIGHTS.values()), 100)
        self.assertNotIn("reachability", scoring.WEIGHTS)
        self.assertEqual(scoring.subscores(record())["reachability"]["weight"], 0)


class TokenEstimate(unittest.TestCase):
    def test_est_tokens_is_payload_bytes_over_four(self):
        import json

        tools = [TOOL, {**TOOL, "name": "b", "description": "unicode: café"}]
        stats = probe._tool_stats(tools)
        expected = round(len(json.dumps(tools, ensure_ascii=False).encode()) / 4)
        self.assertEqual(stats["est_tokens"], expected)


if __name__ == "__main__":
    unittest.main()
