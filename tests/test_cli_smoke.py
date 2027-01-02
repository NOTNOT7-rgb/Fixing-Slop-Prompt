"""End-to-end subprocess CLI smoke tests (no shell=True, no network)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_slopfix(
    args: list[str],
    *,
    input_data: str = "",
    cwd: str | Path | None = None,
    clean_keys: bool = False,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    if clean_keys:
        for key in (
            "OPENAI_API_KEY",
            "OPENAI_BASE_URL",
            "ANTHROPIC_API_KEY",
            "GEMINI_API_KEY",
            "SLOPFIX_OPENAI_MODEL",
            "SLOPFIX_ANTHROPIC_MODEL",
            "SLOPFIX_GEMINI_MODEL",
        ):
            env.pop(key, None)
    return subprocess.run(
        [sys.executable, "-m", "slopfix", *args],
        input=input_data,
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd is not None else str(REPO_ROOT),
        env=env,
        timeout=30,
        check=False,
    )


class TestCLISmoke(unittest.TestCase):
    def test_help(self) -> None:
        proc = _run_slopfix(["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("translate", proc.stdout)

    def test_translate_default_target(self) -> None:
        proc = _run_slopfix(["translate", "fix login bug in src/auth.py"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("<objective>", proc.stdout)
        self.assertIn("</objective>", proc.stdout)
        self.assertIn("[mode:", proc.stderr)

    def test_providers_no_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = _run_slopfix(["providers"], cwd=tmp, clean_keys=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("no llm refinement providers configured", proc.stdout.lower())
        self.assertNotIn("Traceback", proc.stderr)

    def test_analyze(self) -> None:
        proc = _run_slopfix(["analyze", "add dark mode toggle"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Intent:", proc.stdout)
        self.assertIn("Task Type:", proc.stdout)

    def test_targets(self) -> None:
        proc = _run_slopfix(["targets"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in ("claude-code", "antigravity", "codex"):
            self.assertIn(name, proc.stdout)

    def test_mcp_initialize_and_tools_list(self) -> None:
        payload = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            ]
        ) + "\n"
        proc = _run_slopfix(["mcp"], input_data=payload)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["id"], 1)
        self.assertIn("protocolVersion", responses[0]["result"])
        self.assertEqual(responses[1]["id"], 2)
        tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
        self.assertIn("translate_slop_prompt", tool_names)

    def test_no_args_non_tty_welcome(self) -> None:
        proc = _run_slopfix([], input_data="")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("slopfix translate", proc.stdout)
        self.assertIn("slopfix analyze", proc.stdout)


if __name__ == "__main__":
    unittest.main()
