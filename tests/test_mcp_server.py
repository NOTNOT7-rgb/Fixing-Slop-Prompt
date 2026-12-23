"""Tests for slopfix.mcp_server."""

from __future__ import annotations

import io
import json
import unittest
from unittest import mock

from slopfix.mcp_server import run_stdio_server


def _run_mcp_messages(lines: list[str]) -> list[dict[str, object]]:
    stdin_text = "\n".join(lines) + "\n"
    out_buf = io.StringIO()
    with mock.patch("sys.stdin", io.StringIO(stdin_text)), mock.patch("sys.stdout", out_buf):
        run_stdio_server()
    raw_lines = [line for line in out_buf.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in raw_lines]


class TestMCPServer(unittest.TestCase):
    def test_initialize_and_notification(self) -> None:
        responses = _run_mcp_messages(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            ]
        )
        self.assertEqual(len(responses), 1)
        resp = responses[0]
        self.assertEqual(resp["jsonrpc"], "2.0")
        self.assertEqual(resp["id"], 1)
        result = resp["result"]
        assert isinstance(result, dict)
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertEqual(result["serverInfo"], {"name": "slopfix", "version": "0.1.0"})
        self.assertIn("tools", result["capabilities"])

    def test_tools_list(self) -> None:
        responses = _run_mcp_messages(
            [json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})]
        )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        tool_names = {t["name"] for t in result["tools"]}
        self.assertEqual(
            tool_names,
            {"translate_slop_prompt", "analyze_slop_prompt", "list_agent_targets"},
        )

    def test_tools_call_translate(self) -> None:
        responses = _run_mcp_messages(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "translate_slop_prompt",
                            "arguments": {
                                "raw_prompt": "bro plz fix login bug in src/auth.py",
                                "target": "claude-code",
                            },
                        },
                    }
                )
            ]
        )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        content = result["content"]
        self.assertIsInstance(content, list)
        self.assertEqual(content[0]["type"], "text")
        self.assertIn("<objective>", content[0]["text"])

    def test_tools_call_analyze(self) -> None:
        responses = _run_mcp_messages(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {
                            "name": "analyze_slop_prompt",
                            "arguments": {"raw_prompt": "fix login bug in src/auth.py"},
                        },
                    }
                )
            ]
        )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        text = result["content"][0]["text"]
        parsed = json.loads(text)
        self.assertEqual(parsed["task_type"], "bugfix")

    def test_tools_call_list_agent_targets(self) -> None:
        responses = _run_mcp_messages(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "list_agent_targets", "arguments": {}},
                    }
                )
            ]
        )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        text = result["content"][0]["text"]
        parsed = json.loads(text)
        self.assertEqual(len(parsed), 9)

    def test_unknown_method_returns_error(self) -> None:
        responses = _run_mcp_messages(
            [json.dumps({"jsonrpc": "2.0", "id": 99, "method": "does/not/exist"})]
        )
        self.assertEqual(len(responses), 1)
        resp = responses[0]
        self.assertEqual(resp["id"], 99)
        self.assertIn("error", resp)

    def test_unknown_tool_returns_error(self) -> None:
        responses = _run_mcp_messages(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 100,
                        "method": "tools/call",
                        "params": {"name": "unknown_tool", "arguments": {}},
                    }
                )
            ]
        )
        self.assertEqual(len(responses), 1)
        resp = responses[0]
        self.assertEqual(resp["id"], 100)
        self.assertTrue("error" in resp or resp.get("result", {}).get("isError") is True)

    def test_invalid_json_returns_parse_error(self) -> None:
        responses = _run_mcp_messages(["{not valid json"])
        self.assertEqual(len(responses), 1)
        self.assertIn("error", responses[0])

    def test_tools_call_repo_path_outside_cwd_rejected(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=False):
            import os

            os.environ.pop("SLOPFIX_ALLOWED_REPOS", None)
            responses = _run_mcp_messages(
                [
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 101,
                            "method": "tools/call",
                            "params": {
                                "name": "analyze_slop_prompt",
                                "arguments": {
                                    "raw_prompt": "fix bug",
                                    "repo_path": "/etc",
                                },
                            },
                        }
                    )
                ]
            )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        self.assertTrue(result.get("isError"))
        self.assertIn("SLOPFIX_ALLOWED_REPOS", result["content"][0]["text"])

    def test_tools_call_sibling_prefix_bypass_rejected(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            evil = Path(tmp) / "allowed-evil"
            allowed.mkdir()
            evil.mkdir()
            with mock.patch.dict(
                os.environ,
                {"SLOPFIX_ALLOWED_REPOS": str(allowed)},
                clear=False,
            ):
                responses = _run_mcp_messages(
                    [
                        json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "id": 102,
                                "method": "tools/call",
                                "params": {
                                    "name": "analyze_slop_prompt",
                                    "arguments": {
                                        "raw_prompt": "fix bug",
                                        "repo_path": str(evil),
                                    },
                                },
                            }
                        )
                    ]
                )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        assert isinstance(result, dict)
        self.assertTrue(result.get("isError"))
        self.assertIn("SLOPFIX_ALLOWED_REPOS", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
