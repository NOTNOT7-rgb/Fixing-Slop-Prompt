"""Phase 1 & 2 hardening regression tests."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from slopfix.analyzer import _extract_files, analyze_prompt
from slopfix.llm import _format_http_error, _redact_secrets, load_dotenv
from slopfix.mcp_server import run_stdio_server


class TestURLAndShortSecretRedaction(unittest.TestCase):
    def test_url_embedded_credentials_redacted(self) -> None:
        raw = (
            "Failed connecting to https://alice:s3cr3t@api.example.com/v1 "
            "while checking https://api.example.com/v1/models "
            "and notifying mailto:user@example.com"
        )
        redacted = _redact_secrets(raw)
        self.assertNotIn("alice:s3cr3t", redacted)
        self.assertNotIn("s3cr3t", redacted)
        self.assertIn("https://[REDACTED]@api.example.com/v1", redacted)
        self.assertIn("https://api.example.com/v1/models", redacted)
        self.assertIn("mailto:user@example.com", redacted)

    def test_url_embedded_credentials_in_http_error(self) -> None:
        body = {"error": {"message": "proxy failed at https://bob:pw999@proxy.example.com:8443/v1"}}
        exc = urllib.error.HTTPError(
            "https://api.example.com/v1",
            400,
            "Bad Request",
            None,
            io.BytesIO(json.dumps(body).encode("utf-8")),
        )
        msg = _format_http_error(exc)
        self.assertNotIn("bob:pw999", msg)
        self.assertNotIn("pw999", msg)
        self.assertIn("[REDACTED]", msg)

    def test_short_unprefixed_secrets_require_key_indicator(self) -> None:
        tok20 = "aBcDeFgHiJ0123456789"
        self.assertEqual(len(tok20), 20)

        for sample in (
            f"api_key={tok20}",
            f"api-key: {tok20}",
            f"x-api-key: {tok20}",
            f"Authorization: {tok20}",
            f"Authorization: Basic {tok20}",
            f"Authorization: Bearer {tok20}",
            f"Authorization: Token {tok20}",
            f"Bearer {tok20}",
        ):
            with self.subTest(sample=sample):
                redacted = _redact_secrets(sample)
                self.assertNotIn(tok20, redacted, f"Expected redaction for {sample!r}, got {redacted!r}")
                self.assertIn("[REDACTED]", redacted)

        # Standalone 20-char token with no key indicator must NOT be redacted (>=32 threshold kept)
        standalone = f"request id {tok20} finished"
        self.assertIn(tok20, _redact_secrets(standalone))

        # Base64/OAuth Bearer token with '+', '/', and '=' must be fully redacted
        b64_tok = "abc+def/ghi=12345678"
        self.assertEqual(len(b64_tok), 20)
        b64_redacted = _redact_secrets(f"Authorization: Bearer {b64_tok}")
        self.assertNotIn(b64_tok, b64_redacted)
        self.assertNotIn("def/ghi=12345678", b64_redacted)
        self.assertEqual(_redact_secrets(b64_redacted), b64_redacted)


class TestDotenvWarnings(unittest.TestCase):
    def test_unknown_slopfix_key_warns_without_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("SLOPFIX_UNKNOWN_OPT=secretval99\n", encoding="utf-8")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(err):
                loaded = load_dotenv(env_file)
                self.assertEqual(loaded, 0)
                self.assertNotIn("SLOPFIX_UNKNOWN_OPT", os.environ)
        warning = err.getvalue()
        self.assertIn("SLOPFIX_UNKNOWN_OPT", warning)
        self.assertNotIn("secretval99", warning)

    def test_symlinked_env_outside_cwd_warns(self) -> None:
        with tempfile.TemporaryDirectory() as outside_tmp, tempfile.TemporaryDirectory() as cwd_tmp:
            target = Path(outside_tmp) / "real.env"
            target.write_text("OPENAI_API_KEY=sk-dummy-symlink-123456\n", encoding="utf-8")
            link = Path(cwd_tmp) / ".env"
            link.symlink_to(target)

            err = io.StringIO()
            old_cwd = os.getcwd()
            os.chdir(cwd_tmp)
            try:
                with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(err):
                    load_dotenv()
            finally:
                os.chdir(old_cwd)
            warning = err.getvalue()
            self.assertIn("symlink", warning.lower())
            self.assertNotIn("sk-dummy-symlink-123456", warning)


class TestWindowsPathsAndRiskInflections(unittest.TestCase):
    def test_windows_backslash_paths_extracted(self) -> None:
        files = _extract_files(r"fix bug in src\app.py and .\src\util.ts")
        self.assertIn(r"src\app.py", files)
        self.assertIn(r".\src\util.ts", files)

    def test_backslash_extraction_is_linear_and_capped(self) -> None:
        long_bs = "a\\" * 5000 + "app.py"
        start = time.perf_counter()
        res = _extract_files(long_bs)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.2)
        self.assertIsInstance(res, list)
        self.assertTrue(all(len(f) <= 512 for f in res))

    def test_leading_backslash_rejected(self) -> None:
        files = _extract_files(r"ignore \Windows\System32\cmd.exe")
        self.assertNotIn(r"\Windows\System32\cmd.exe", files)

    def test_high_risk_keyword_inflections(self) -> None:
        for kw in ("decrypted", "decryption", "deployer", "migrator", "unauthorised"):
            with self.subTest(keyword=kw):
                spec = analyze_prompt(f"check {kw} logic in src/app.py")
                self.assertEqual(spec.risk_level, "high")

        # Existing F4 false positives remain non-high
        for benign in ("add product page", "add author bio", "rename tokenizer variable"):
            with self.subTest(benign=benign):
                self.assertNotEqual(analyze_prompt(benign).risk_level, "high")


class TestMCPOversizedLine(unittest.TestCase):
    def test_two_mib_single_line_returns_error_and_continues(self) -> None:
        huge_line = "{" + "a" * (2 * 1024 * 1024) + "\n"
        ping_line = json.dumps({"jsonrpc": "2.0", "id": 42, "method": "ping"}) + "\n"
        stdin = io.StringIO(huge_line + ping_line)
        stdout = io.StringIO()

        run_stdio_server(stdin=stdin, stdout=stdout)

        lines = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 2, f"Expected 2 responses, got {lines}")
        self.assertIn("error", lines[0])
        self.assertEqual(lines[0]["error"]["code"], -32600)
        self.assertIn("exceeds", lines[0]["error"]["message"].lower())

        self.assertEqual(lines[1]["id"], 42)
        self.assertEqual(lines[1]["result"], {})


if __name__ == "__main__":
    unittest.main()
