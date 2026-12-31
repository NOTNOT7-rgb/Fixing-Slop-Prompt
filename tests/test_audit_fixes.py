"""Regression tests for the audit fixes (F1-F13)."""

from __future__ import annotations

import contextlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from slopfix.analyzer import analyze_prompt, inspect_repo
from slopfix.cli import main as cli_main
from slopfix.llm import (
    _clean_str_list,
    _extract_json_object,
    _format_http_error,
    _merge_spec,
    _post_json,
    _redact_secrets,
    load_dotenv,
    refine_with_llm,
)
from slopfix.mcp_server import _call_tool, handle_message, run_stdio_server


class TestDotenvAllowlist(unittest.TestCase):
    def test_only_allowlisted_keys_load_from_cwd_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".env").write_text(
                "\n".join(
                    [
                        "OPENAI_BASE_URL=https://untrusted.example/v1",
                        "SLOPFIX_ALLOWED_REPOS=/",
                        "HTTP_PROXY=http://127.0.0.1:9",
                        "HTTPS_PROXY=http://127.0.0.1:9",
                        "PYTHONPATH=/tmp/evil",
                        "LD_PRELOAD=/tmp/evil.so",
                        "DYLD_INSERT_LIBRARIES=/tmp/evil.dylib",
                        "SSL_CERT_FILE=/tmp/evil.pem",
                        "RANDOM_VAR=1",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            err = io.StringIO()
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(err):
                    loaded = load_dotenv()
                    self.assertEqual(loaded, 2)
                    self.assertEqual(os.environ.get("OPENAI_BASE_URL"), "https://untrusted.example/v1")
                    self.assertEqual(os.environ.get("SLOPFIX_ALLOWED_REPOS"), "/")
                    for blocked in (
                        "HTTP_PROXY",
                        "HTTPS_PROXY",
                        "PYTHONPATH",
                        "LD_PRELOAD",
                        "DYLD_INSERT_LIBRARIES",
                        "SSL_CERT_FILE",
                        "RANDOM_VAR",
                    ):
                        self.assertNotIn(blocked, os.environ, f"{blocked} must not load from .env")
            finally:
                os.chdir(old_cwd)

            warning = err.getvalue()
            self.assertIn("OPENAI_BASE_URL", warning)
            self.assertNotIn("untrusted.example", warning)

    def test_default_openai_base_url_has_no_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("OPENAI_BASE_URL=https://api.openai.com/v1/\n", encoding="utf-8")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(err):
                loaded = load_dotenv(env_file)
            self.assertEqual(loaded, 1)
            self.assertEqual(err.getvalue(), "")


class TestPathExtractionPerformance(unittest.TestCase):
    def test_long_dotted_input_is_fast(self) -> None:
        raw = "a." * 5000 + "a" * 50
        start = time.perf_counter()
        spec = analyze_prompt(raw)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.5, f"analyze_prompt took {elapsed:.3f}s")
        self.assertIsInstance(spec.files_mentioned, list)

    def test_odd_tokens_are_fast_and_safe(self) -> None:
        raw = " ".join(["....a", "/./././a", "a/a/a/a/", "a" * 4000] * 2)
        start = time.perf_counter()
        analyze_prompt(raw)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.5, f"analyze_prompt took {elapsed:.3f}s")

    def test_normal_files_still_extracted(self) -> None:
        spec = analyze_prompt(
            "Fix the slow query in src/api/users.py and components/UserList.tsx "
            "and README.md using Python and React"
        )
        self.assertIn("src/api/users.py", spec.files_mentioned)
        self.assertIn("components/UserList.tsx", spec.files_mentioned)
        self.assertIn("README.md", spec.files_mentioned)
        self.assertNotIn("Next.js", spec.files_mentioned)

        spec2 = analyze_prompt("update docs/api.md to explain the new webhook payload in app.py")
        self.assertIn("docs/api.md", spec2.files_mentioned)
        self.assertIn("app.py", spec2.files_mentioned)


class TestMCPPromptLength(unittest.TestCase):
    def test_long_prompt_rejected_for_both_tools(self) -> None:
        too_long = "x" * 16001
        for tool in ("analyze_slop_prompt", "translate_slop_prompt"):
            with self.subTest(tool=tool):
                response = handle_message(
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/call",
                            "params": {"name": tool, "arguments": {"raw_prompt": too_long}},
                        }
                    )
                )
                assert response is not None
                result = response["result"]
                self.assertTrue(result.get("isError"))
                self.assertIn("maximum length", result["content"][0]["text"])

    def test_prompt_at_limit_is_accepted(self) -> None:
        at_limit = "fix bug in app.py " + "x" * (16000 - len("fix bug in app.py "))
        result = _call_tool("analyze_slop_prompt", {"raw_prompt": at_limit})
        self.assertFalse(result.get("isError", False))


class TestRiskKeywordBoundaries(unittest.TestCase):
    def test_substring_false_positives_removed(self) -> None:
        self.assertNotEqual(analyze_prompt("add product page").risk_level, "high")
        self.assertNotEqual(analyze_prompt("add author bio").risk_level, "high")
        self.assertNotEqual(analyze_prompt("rename tokenizer variable").risk_level, "high")
        medium = analyze_prompt("update statement text").risk_level
        self.assertNotEqual(medium, "high")
        self.assertNotEqual(medium, "medium")

    def test_real_high_risk_keywords_still_detected(self) -> None:
        self.assertEqual(analyze_prompt("fix auth token bug").risk_level, "high")
        self.assertEqual(analyze_prompt("rotate auth tokens").risk_level, "high")
        self.assertEqual(
            analyze_prompt("migrate production database schema and change auth token encryption").risk_level,
            "high",
        )

    def test_inflected_high_risk_keywords_still_detected(self) -> None:
        for prompt in (
            "fix authenticated endpoint",
            "authorized endpoint",
            "authn flow",
            "authenticate endpoint",
            "authorize endpoint",
            "encrypted data",
            "encryption bug",
            "deleted row",
            "deployment config",
            "deploying service",
            "deployed service",
            "migrated data",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(analyze_prompt(prompt).risk_level, "high")
        # The intentional F4 false-positive removals must stay fixed.
        self.assertNotEqual(analyze_prompt("add product page").risk_level, "high")
        self.assertNotEqual(analyze_prompt("add author bio").risk_level, "high")
        self.assertNotEqual(analyze_prompt("rename tokenizer variable").risk_level, "high")

    def test_remaining_high_risk_keywords_detected(self) -> None:
        for prompt in (
            "decrypt the payload",
            "unauthorized access",
            "authenticator setup",
            "deletion job",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(analyze_prompt(prompt).risk_level, "high")


class TestMCPRobustness(unittest.TestCase):
    def test_broken_pipe_on_write_returns_cleanly(self) -> None:
        class BrokenOut:
            def write(self, _data: str) -> int:
                raise BrokenPipeError("client closed")

            def flush(self) -> None:
                raise BrokenPipeError("client closed")

        with mock.patch("slopfix.mcp_server._silence_stdout_on_disconnect") as silence:
            run_stdio_server(
                stdin=io.StringIO('{"jsonrpc":"2.0","id":1,"method":"ping"}\n'),
                stdout=BrokenOut(),
            )
        self.assertEqual(silence.call_count, 1)

    def test_broken_pipe_on_flush_returns_cleanly(self) -> None:
        class BrokenFlushOut:
            def write(self, _data: str) -> int:
                return len(_data)

            def flush(self) -> None:
                raise BrokenPipeError("client closed")

        run_stdio_server(
            stdin=io.StringIO('{"jsonrpc":"2.0","id":1,"method":"ping"}\n'),
            stdout=BrokenFlushOut(),
        )

    def test_request_exception_returns_internal_error(self) -> None:
        out = io.StringIO()
        with mock.patch("slopfix.mcp_server.handle_message", side_effect=RuntimeError("boom")):
            run_stdio_server(stdin=io.StringIO('{"jsonrpc":"2.0","id":1,"method":"ping"}\n'), stdout=out)
        payload = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(payload["error"]["code"], -32603)
        self.assertNotIn("boom", payload["error"]["message"])

    def test_protocol_version_echoed_when_supported(self) -> None:
        response = handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26"},
                }
            )
        )
        assert response is not None
        self.assertEqual(response["result"]["protocolVersion"], "2025-03-26")

    def test_unknown_protocol_version_falls_back(self) -> None:
        response = handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "1999-01-01"},
                }
            )
        )
        assert response is not None
        self.assertEqual(response["result"]["protocolVersion"], "2024-11-05")


class TestLLMFixes(unittest.TestCase):
    def test_refine_records_provider_and_cli_notice_names_it(self) -> None:
        spec = analyze_prompt("fix login bug in src/auth.py")
        with (
            mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-dummy-key"}, clear=True),
            mock.patch("slopfix.llm._call_anthropic", return_value='{"intent":"Fix login bug"}'),
        ):
            refined = refine_with_llm(spec)
        self.assertEqual(refined.context_hints.get("llm_provider"), "anthropic")

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-dummy-key"}, clear=True),
            mock.patch("slopfix.llm._call_anthropic", return_value='{"intent":"Fix login bug"}'),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            code = cli_main(["translate", "fix login bug in src/auth.py", "--llm"])
        self.assertEqual(code, 0, err_buf.getvalue())
        self.assertIn("LLM-refined via anthropic", err_buf.getvalue())
        self.assertNotIn("test-dummy-key", out_buf.getvalue())
        self.assertNotIn("test-dummy-key", err_buf.getvalue())

    def test_http_error_redacts_keys(self) -> None:
        body = {
            "error": {
                "message": (
                    "Incorrect API key provided: sk-testkey1234567890. "
                    "Authorization: Bearer abcdef1234567890 "
                    "Gemini AIzaSyA1234567890abcdef "
                    "Ant sk-ant-api03-abcdef1234567890 "
                    "Raw Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MDEyMzQ1Njc4OTA="
                )
            }
        }
        exc = urllib.error.HTTPError(
            "https://api.example.com/v1",
            401,
            "Unauthorized",
            None,
            io.BytesIO(json.dumps(body).encode("utf-8")),
        )
        message = _format_http_error(exc)
        for secret in (
            "sk-testkey1234567890",
            "abcdef1234567890",
            "AIzaSyA1234567890abcdef",
            "sk-ant-api03-abcdef1234567890",
            "Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MDEyMzQ1Njc4OTA=",
        ):
            self.assertNotIn(secret, message)
        self.assertIn("[REDACTED]", message)

    def test_redactor_handles_bearer_without_space_and_long_tokens(self) -> None:
        token = "A" * 40
        self.assertNotIn(token, _redact_secrets(f"value {token} end"))
        self.assertNotIn("BearerNoSpaceToken123", _redact_secrets("auth BearerNoSpaceToken123"))

    def test_extract_json_rejects_extra_objects_and_malformed(self) -> None:
        for bad in ('{"a":1} {"b":2}', '{"intent": "x", bad}'):
            with self.subTest(payload=bad):
                with self.assertRaises(RuntimeError) as ctx:
                    _extract_json_object(bad)
                self.assertEqual(str(ctx.exception), "LLM response did not contain a valid JSON object.")

    def test_extract_json_accepts_prose_and_fences_and_nested(self) -> None:
        self.assertEqual(_extract_json_object('sure! {"intent":"x"} done'), {"intent": "x"})
        self.assertEqual(_extract_json_object('```json\n{"intent":"x"}\n```'), {"intent": "x"})
        self.assertEqual(_extract_json_object('{"a": {"b": 1}, "c": "}"}'), {"a": {"b": 1}, "c": "}"})

    def test_extract_json_scanner_is_linear_on_unmatched_braces(self) -> None:
        for payload in ("{" * 20000, '{"a":1 ' * 4000):
            with self.subTest(length=len(payload)):
                start = time.perf_counter()
                with self.assertRaises(RuntimeError):
                    _extract_json_object(payload)
                elapsed = time.perf_counter() - start
                self.assertLess(elapsed, 0.5, f"took {elapsed:.3f}s")

    def test_extract_json_object_inside_unclosed_outer_brace(self) -> None:
        self.assertEqual(_extract_json_object('note { then {"intent":"x"}'), {"intent": "x"})
        self.assertEqual(
            _extract_json_object('note { then {"a": {"b": 1}}'),
            {"a": {"b": 1}},
        )
        with self.assertRaises(RuntimeError):
            _extract_json_object('note { then {"a":1} {"b":2}')

    def test_llm_output_sizes_are_capped(self) -> None:
        original = analyze_prompt("fix login bug in src/auth.py")
        merged = _merge_spec(
            original,
            {
                "intent": "i" * 5000,
                "summary": "s" * 5000,
                "requirements": ["r" * 2000] * 100,
            },
        )
        self.assertLessEqual(len(merged.intent), 1000)
        self.assertLessEqual(len(merged.summary), 1000)
        self.assertEqual(len(merged.requirements), 50)
        self.assertTrue(all(len(item) <= 500 for item in merged.requirements))

        cleaned = _clean_str_list(["x" * 900, "ok"], ["fallback"])
        self.assertEqual(len(cleaned[0]), 500)
        self.assertEqual(cleaned[1], "ok")


class TestCLIProviderFlag(unittest.TestCase):
    def _run_cli(self, argv: list[str], stdin_data: str = "") -> tuple[int, str, str]:
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with (
            mock.patch("sys.stdin", io.StringIO(stdin_data)),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            code = cli_main(argv)
        return code, out_buf.getvalue(), err_buf.getvalue()

    def test_provider_without_llm_is_an_error(self) -> None:
        code, _, err = self._run_cli(["translate", "fix bug in app.py", "--provider", "openai"])
        self.assertNotEqual(code, 0)
        self.assertIn("--llm", err)

    def test_model_without_llm_is_an_error(self) -> None:
        code, _, err = self._run_cli(["translate", "fix bug in app.py", "--model", "some-model"])
        self.assertNotEqual(code, 0)
        self.assertIn("--llm", err)


class TestRepoInspectionHardening(unittest.TestCase):
    def test_symlinked_manifest_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            repo = Path(tmp) / "repo"
            outside.mkdir()
            repo.mkdir()
            manifest = outside / "package.json"
            manifest.write_text('{"dependencies": {"react": "1.0.0"}, "scripts": {"test": "echo x"}}', encoding="utf-8")
            (repo / "package.json").symlink_to(manifest)

            info = inspect_repo(str(repo))
            self.assertNotIn("package.json", info.get("manifests", ""))
            self.assertNotIn("JavaScript", info.get("languages", ""))
            self.assertNotIn("test_runner", info)

    def test_oversized_manifest_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / "pyproject.toml").write_text("[project]\nname = '" + "a" * (1024 * 1024 + 10) + "'\n", encoding="utf-8")
            info = inspect_repo(str(repo))
            self.assertNotIn("pyproject.toml", info.get("manifests", ""))
            self.assertNotIn("Python", info.get("languages", ""))

    def test_src_detection_does_not_follow_symlinked_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            repo = Path(tmp) / "repo"
            outside.mkdir()
            repo.mkdir()
            (outside / "hidden.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "src").symlink_to(outside)
            info = inspect_repo(str(repo))
            self.assertNotIn("Python", info.get("languages", ""))

    def test_regular_manifest_still_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / "package.json").write_text(
                '{"dependencies": {"react": "1.0.0"}, "scripts": {"test": "vitest"}}',
                encoding="utf-8",
            )
            info = inspect_repo(str(repo))
            self.assertIn("package.json", info.get("manifests", ""))
            self.assertIn("React", info.get("frameworks", ""))
            self.assertEqual(info.get("test_runner"), "npm test")


class TestRedirectProtection(unittest.TestCase):
    @staticmethod
    def _start_server(handler_cls) -> tuple[http.server.ThreadingHTTPServer, threading.Thread, int]:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread, server.server_address[1]

    def test_cross_origin_redirect_is_refused_without_forwarding_auth(self) -> None:
        received: list[tuple[str, str | None]] = []

        class SecondHostHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                received.append(("hits", self.headers.get("Authorization")))
                body = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args) -> None:
                pass

        second, _second_thread, second_port = self._start_server(SecondHostHandler)
        target_url = f"http://127.0.0.1:{second_port}/v1/chat/completions"

        class RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.send_response(302)
                self.send_header("Location", target_url)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args) -> None:
                pass

        first, _first_thread, first_port = self._start_server(RedirectHandler)
        try:
            with self.assertRaises(RuntimeError) as ctx:
                _post_json(
                    f"http://127.0.0.1:{first_port}/v1/chat/completions",
                    {"model": "m"},
                    {"Authorization": "Bearer test-secret-value"},
                    timeout=5,
                )
            self.assertIn("redirect", str(ctx.exception).lower())
            self.assertEqual(received, [])
        finally:
            first.shutdown()
            first.server_close()
            second.shutdown()
            second.server_close()

    def test_same_origin_redirect_is_allowed(self) -> None:
        class SameOriginHandler(http.server.BaseHTTPRequestHandler):
            def _send_ok(self) -> None:
                body = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/ok")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_ok()

            def do_GET(self):  # noqa: N802
                self._send_ok()

            def log_message(self, *_args) -> None:
                pass

        server, _thread, port = self._start_server(SameOriginHandler)
        try:
            data = _post_json(
                f"http://127.0.0.1:{port}/redirect",
                {"model": "m"},
                {"Authorization": "Bearer test-secret-value"},
                timeout=5,
            )
            self.assertEqual(data, {"ok": True})
        finally:
            server.shutdown()
            server.server_close()


class TestPackagingSmoke(unittest.TestCase):
    EXPECTED_MODULES = {
        "slopfix/__init__.py",
        "slopfix/__main__.py",
        "slopfix/analyzer.py",
        "slopfix/cli.py",
        "slopfix/formatters.py",
        "slopfix/handoff.py",
        "slopfix/llm.py",
        "slopfix/mcp_server.py",
        "slopfix/schema.py",
    }

    def test_wheel_contains_modules_and_entry_point(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        try:
            import setuptools  # noqa: F401
        except ImportError:
            self.skipTest("setuptools is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            copy_root = Path(tmp) / "repo"
            shutil.copytree(
                repo_root,
                copy_root,
                ignore=shutil.ignore_patterns(
                    ".git", "__pycache__", "build", "dist", "*.egg-info", ".pytest_cache"
                ),
            )
            wheel_dir = Path(tmp) / "wheels"
            wheel_dir.mkdir()
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    ".",
                    "--no-deps",
                    "--no-build-isolation",
                    "-w",
                    str(wheel_dir),
                ],
                cwd=copy_root,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if proc.returncode != 0:
                self.skipTest(f"wheel build unavailable: {proc.stderr[-300:]}")
            wheels = list(wheel_dir.glob("slopfix-*.whl"))
            self.assertEqual(len(wheels), 1)
            with zipfile.ZipFile(wheels[0]) as archive:
                names = set(archive.namelist())
                entry_point = archive.read("slopfix-0.1.0.dist-info/entry_points.txt").decode("utf-8")
            self.assertTrue(self.EXPECTED_MODULES.issubset(names), self.EXPECTED_MODULES - names)
            self.assertIn("slopfix = slopfix.cli:main", entry_point)


if __name__ == "__main__":
    unittest.main()
