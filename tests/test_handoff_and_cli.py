"""Tests for slopfix.handoff and slopfix.cli."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from slopfix.analyzer import analyze_prompt
from slopfix.cli import main as cli_main
from slopfix.formatters import format_prompt
from slopfix.handoff import (
    build_handoff_command,
    copy_to_clipboard,
    dispatch_to_agent,
    write_prompt_file,
)


class TestHandoff(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = analyze_prompt("fix login bug in src/auth.py")
        self.claude_tp = format_prompt(self.spec, "claude-code")
        self.generic_tp = format_prompt(self.spec, "generic")

    def test_build_handoff_command(self) -> None:
        cmd = build_handoff_command(self.claude_tp)
        self.assertIsInstance(cmd, list)
        assert cmd is not None
        self.assertEqual(cmd[0], "claude")
        self.assertIn(self.claude_tp.prompt, cmd)

        self.assertIsNone(build_handoff_command(self.generic_tp))

    def test_dispatch_dry_run_default_safety(self) -> None:
        res = dispatch_to_agent(self.claude_tp)
        self.assertFalse(res["executed"])
        self.assertEqual(res["target"], "claude-code")
        self.assertEqual(res["reason"], "dry_run")
        self.assertEqual(res["prompt_length"], len(self.claude_tp.prompt))
        self.assertIsInstance(res["command"], list)

    def test_dispatch_missing_binary_error(self) -> None:
        with mock.patch("slopfix.handoff.shutil.which", return_value=None):
            res = dispatch_to_agent(self.claude_tp, execute=True)
        self.assertFalse(res["executed"])
        self.assertIn("error", res)
        self.assertIn("not found", str(res["error"]).lower())

    def test_dispatch_no_cli_command(self) -> None:
        res = dispatch_to_agent(self.generic_tp, execute=True)
        self.assertFalse(res["executed"])

    def test_write_prompt_file_creates_parents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "dir" / "prompt.md"
            resolved = write_prompt_file(self.claude_tp, str(out_path))
            self.assertTrue(Path(resolved).exists())
            self.assertEqual(Path(resolved).read_text(encoding="utf-8"), self.claude_tp.prompt)

    def test_copy_to_clipboard_unavailable_returns_false(self) -> None:
        with mock.patch("slopfix.handoff.shutil.which", return_value=None):
            self.assertFalse(copy_to_clipboard("hello"))


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str], stdin_data: str = "") -> tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with (
            mock.patch("sys.stdin", io.StringIO(stdin_data)),
            redirect_stdout(out_buf),
            redirect_stderr(err_buf),
        ):
            code = cli_main(argv)
        return code, out_buf.getvalue(), err_buf.getvalue()

    def test_translate_basic_and_json(self) -> None:
        code, out, err = self._run_cli(
            ["translate", "bro plz fix my login bug in src/auth.py", "-t", "claude-code"]
        )
        self.assertEqual(code, 0, f"stderr: {err}")
        self.assertIn("<objective>", out)

        code, out, err = self._run_cli(
            ["translate", "fix login bug", "-t", "agy", "--json"]
        )
        self.assertEqual(code, 0, f"stderr: {err}")
        data = json.loads(out)
        self.assertEqual(data["target"], "antigravity")
        self.assertIn("prompt", data)
        self.assertIn("spec", data)

    def test_translate_stdin_piping(self) -> None:
        code, out, err = self._run_cli(
            ["translate", "-", "-t", "codex"],
            stdin_data="refactor parser.py to be cleaner",
        )
        self.assertEqual(code, 0, f"stderr: {err}")
        self.assertIn("parser.py", out)

        code, out, err = self._run_cli(
            ["translate", "-t", "gemini"],
            stdin_data="add unit tests for auth.py",
        )
        self.assertEqual(code, 0, f"stderr: {err}")
        self.assertIn("auth.py", out)

    def test_translate_out_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "out.md"
            code, _, err = self._run_cli(
                ["translate", "fix bug in app.py", "-t", "generic", "--out", str(out_file)]
            )
            self.assertEqual(code, 0, f"stderr: {err}")
            self.assertTrue(out_file.exists())
            self.assertIn("app.py", out_file.read_text(encoding="utf-8"))

    def test_translate_invalid_target_nonzero_exit(self) -> None:
        code, _, err = self._run_cli(["translate", "fix bug", "-t", "not-a-real-agent"])
        self.assertNotEqual(code, 0)
        self.assertTrue(len(err.strip()) > 0)

    def test_analyze_and_json(self) -> None:
        code, out, err = self._run_cli(["analyze", "fix login bug in src/auth.py"])
        self.assertEqual(code, 0, f"stderr: {err}")
        self.assertIn("bugfix", out.lower())

        code, out, err = self._run_cli(["analyze", "fix login bug in src/auth.py", "--json"])
        self.assertEqual(code, 0, f"stderr: {err}")
        data = json.loads(out)
        self.assertEqual(data["task_type"], "bugfix")
        self.assertIn("src/auth.py", data["files_mentioned"])

    def test_targets_and_json(self) -> None:
        code, out, err = self._run_cli(["targets"])
        self.assertEqual(code, 0, f"stderr: {err}")
        self.assertIn("claude-code", out)
        self.assertIn("antigravity", out)

        code, out, err = self._run_cli(["targets", "--json"])
        self.assertEqual(code, 0, f"stderr: {err}")
        data = json.loads(out)
        self.assertEqual(len(data), 9)

    def test_providers_and_json(self) -> None:
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test"}, clear=True):
            code, out, err = self._run_cli(["providers"])
            self.assertEqual(code, 0, f"stderr: {err}")
            self.assertIn("openai", out.lower())

            code, out, err = self._run_cli(["providers", "--json"])
            self.assertEqual(code, 0, f"stderr: {err}")
            data = json.loads(out)
            self.assertIn("openai", data)


if __name__ == "__main__":
    unittest.main()
