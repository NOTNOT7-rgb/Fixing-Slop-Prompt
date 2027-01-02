"""Tests for slopfix.schema, slopfix.analyzer, and slopfix.llm."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from slopfix.analyzer import analyze_prompt, inspect_repo
from slopfix.llm import list_available_providers, refine_with_llm
from slopfix.schema import AgentTarget, TranslatedPrompt


class TestSchema(unittest.TestCase):
    def test_prompt_spec_to_dict_json_serializable(self) -> None:
        spec = analyze_prompt("fix login bug in src/auth.py")
        data = spec.to_dict()
        self.assertIsInstance(data, dict)
        serialized = json.dumps(data)
        self.assertIsInstance(serialized, str)
        expected_keys = {
            "raw_prompt",
            "intent",
            "summary",
            "task_type",
            "scope",
            "requirements",
            "constraints",
            "acceptance_criteria",
            "ambiguities",
            "assumptions",
            "context_hints",
            "files_mentioned",
            "tech_stack",
            "risk_level",
        }
        self.assertTrue(expected_keys.issubset(data.keys()))

    def test_agent_target_and_translated_prompt_to_dict(self) -> None:
        target = AgentTarget(
            name="demo",
            display_name="Demo Agent",
            aliases=("d",),
            description="A demo agent",
            output_format="markdown",
            cli_command=["demo", "-p"],
            supports_stdin=True,
            best_for="testing",
        )
        self.assertEqual(json.loads(json.dumps(target.to_dict()))["name"], "demo")

        spec = analyze_prompt("add docs for README.md")
        tp = TranslatedPrompt(
            target="demo",
            spec=spec,
            prompt="Do the thing",
            metadata={"source": "unit-test"},
        )
        tp_dict = json.loads(json.dumps(tp.to_dict()))
        self.assertEqual(tp_dict["target"], "demo")
        self.assertEqual(tp_dict["prompt"], "Do the thing")
        self.assertEqual(tp_dict["metadata"], {"source": "unit-test"})
        self.assertIn("task_type", tp_dict["spec"])


class TestAnalyzer(unittest.TestCase):
    def test_slop_phrase_stripping(self) -> None:
        raw = "bro plz kinda just make it work and fix my login bug somehow"
        spec = analyze_prompt(raw)
        self.assertEqual(spec.raw_prompt, raw)
        cleaned = f"{spec.intent} {spec.summary}".lower()
        for filler in ("bro ", "plz", "kinda", "just make it work", "somehow"):
            self.assertNotIn(filler, cleaned, f"Expected filler {filler!r} stripped from {cleaned!r}")
        self.assertIn("login", cleaned)

    def test_task_type_classification(self) -> None:
        cases = [
            ("fix the crash when user logs in with empty password", "bugfix"),
            ("add a new dark mode toggle feature to settings page", "feature"),
            ("refactor the payment service module to remove duplicated logic", "refactor"),
            ("write unit tests for the user registration validator", "test"),
            ("update README documentation and API usage guide", "docs"),
            ("review this authentication middleware for security issues", "review"),
            ("set up Dockerfile and GitHub Actions CI pipeline", "infra"),
        ]
        for prompt, expected_type in cases:
            with self.subTest(prompt=prompt, expected=expected_type):
                spec = analyze_prompt(prompt)
                self.assertEqual(spec.task_type, expected_type)

    def test_file_path_and_tech_stack_extraction(self) -> None:
        raw = (
            "Fix the slow query in src/api/users.py and components/UserList.tsx "
            "using Python, React, and PostgreSQL"
        )
        spec = analyze_prompt(raw)
        self.assertIn("src/api/users.py", spec.files_mentioned)
        self.assertIn("components/UserList.tsx", spec.files_mentioned)
        stack_lower = {item.lower() for item in spec.tech_stack}
        self.assertTrue(
            any("python" in s for s in stack_lower),
            f"Expected python in tech_stack, got {spec.tech_stack}",
        )
        self.assertTrue(
            any("react" in s for s in stack_lower),
            f"Expected react in tech_stack, got {spec.tech_stack}",
        )
        self.assertTrue(
            any("postgres" in s for s in stack_lower),
            f"Expected postgres in tech_stack, got {spec.tech_stack}",
        )

    def test_ambiguity_detection_on_vague_prompt(self) -> None:
        spec = analyze_prompt("fix it bro make it better")
        self.assertGreater(len(spec.ambiguities), 0)

    def test_acceptance_criteria_generation(self) -> None:
        spec = analyze_prompt("fix login bug in src/auth.py so empty passwords return 400")
        self.assertGreater(len(spec.acceptance_criteria), 0)
        self.assertTrue(all(isinstance(c, str) and c.strip() for c in spec.acceptance_criteria))

    def test_risk_level_valid_and_escalates(self) -> None:
        low_spec = analyze_prompt("fix typo in docs/notes.md")
        high_spec = analyze_prompt(
            "migrate production database schema and change auth token encryption"
        )
        self.assertIn(low_spec.risk_level, ("low", "medium", "high"))
        self.assertIn(high_spec.risk_level, ("low", "medium", "high"))
        self.assertEqual(high_spec.risk_level, "high")

    def test_context_hints_merged(self) -> None:
        repo_root = str(Path(__file__).resolve().parent.parent)
        spec = analyze_prompt(
            "add a helper function",
            context={"custom_key": "custom_value"},
            repo_path=repo_root,
        )
        self.assertEqual(spec.context_hints.get("custom_key"), "custom_value")
        self.assertTrue(len(spec.context_hints) >= 2)


class TestInspectRepo(unittest.TestCase):
    def test_inspect_real_repo_path(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        info = inspect_repo(str(repo_root))
        self.assertIsInstance(info, dict)
        self.assertTrue(len(info) > 0)
        self.assertEqual(info.get("repo_name"), repo_root.name)
        values_joined = " ".join(info.values()).lower()
        self.assertIn("python", values_joined)

    def test_inspect_nonexistent_path_does_not_crash(self) -> None:
        info = inspect_repo("/nonexistent/path/that/should/never/exist/slopfix")
        self.assertIsInstance(info, dict)

    def test_inspect_none_path_does_not_crash(self) -> None:
        info = inspect_repo(None)
        self.assertIsInstance(info, dict)

    def test_inspect_temp_python_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "pyproject.toml").write_text(
                '[project]\nname = "sample-app"\n', encoding="utf-8"
            )
            info = inspect_repo(tmp)
            joined = " ".join(f"{k}:{v}" for k, v in info.items()).lower()
            self.assertIn("python", joined)

    def test_analyze_repo_fuzzy_match_found(self) -> None:
        repo_root = str(Path(__file__).resolve().parent.parent)
        spec = analyze_prompt("fix the analyzer bug", repo_path=repo_root)
        matched = spec.context_hints.get("matched_files", "")
        self.assertIn("src/slopfix/analyzer.py", matched)

    def test_analyze_repo_fuzzy_match_no_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "src").mkdir()
            Path(tmp, "src", "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            spec = analyze_prompt("fix the quantum_billing bug", repo_path=tmp)
            matched = spec.context_hints.get("matched_files", "")
            self.assertIn("No matching files found in repo for:", matched)
            self.assertIn("quantum_billing", matched)

    def test_analyze_repo_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = analyze_prompt("fix login bug", repo_path=tmp)
            self.assertIn("No matching files found in repo for:", spec.context_hints.get("matched_files", ""))

    def test_analyze_repo_nonexistent_path_sets_repo_error(self) -> None:
        spec = analyze_prompt(
            "fix login bug",
            repo_path="/nonexistent/path/that/should/never/exist/slopfix",
        )
        self.assertIn("not found", spec.context_hints.get("repo_error", "").lower())


class TestLLM(unittest.TestCase):
    def test_list_available_providers_empty(self) -> None:
        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")
        }
        with mock.patch.dict(os.environ, clean_env, clear=True):
            self.assertEqual(list_available_providers(), [])

    def test_list_available_providers_detects_keys(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "test-openai-key",
                "ANTHROPIC_API_KEY": "test-anthropic-key",
                "GEMINI_API_KEY": "test-gemini-key",
            },
            clear=True,
        ):
            providers = list_available_providers()
            self.assertIn("openai", providers)
            self.assertIn("anthropic", providers)
            self.assertIn("gemini", providers)
            # Ensure secrets are never returned
            for p in providers:
                self.assertNotIn("test-", p)

    def test_refine_with_llm_raises_when_no_keys(self) -> None:
        spec = analyze_prompt("fix login bug")
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                refine_with_llm(spec)

    def test_refine_with_llm_raises_when_requested_provider_missing_key(self) -> None:
        spec = analyze_prompt("fix login bug")
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=True):
            with self.assertRaises(RuntimeError):
                refine_with_llm(spec, provider="anthropic")

    def test_refine_with_llm_rejects_oversized_prompt(self) -> None:
        from slopfix.schema import MAX_PROMPT_CHARS

        spec = analyze_prompt("x" * (MAX_PROMPT_CHARS + 10))
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                refine_with_llm(spec, provider="openai")
        self.assertIn("exceeds", str(ctx.exception).lower())

    def test_refine_with_llm_rejects_non_https_remote_base_url(self) -> None:
        spec = analyze_prompt("fix login bug")
        with mock.patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "test-key",
                "OPENAI_BASE_URL": "http://evil.example.com/v1",
            },
            clear=True,
        ):
            with self.assertRaises(RuntimeError) as ctx:
                refine_with_llm(spec, provider="openai")
        self.assertIn("https", str(ctx.exception).lower())

    def test_load_dotenv_parses_and_respects_existing_env(self) -> None:
        from slopfix.llm import load_dotenv

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "# comment line",
                        "",
                        'export SLOPFIX_OPENAI_MODEL="quoted value"',
                        "SLOPFIX_ANTHROPIC_MODEL='single value'",
                        "SLOPFIX_GEMINI_MODEL=plain_value",
                        "OPENAI_API_KEY=from_file",
                        "not a valid line",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "from_shell"},
                clear=True,
            ):
                loaded = load_dotenv(env_file)
                self.assertEqual(loaded, 3)
                self.assertEqual(os.environ.get("SLOPFIX_OPENAI_MODEL"), "quoted value")
                self.assertEqual(os.environ.get("SLOPFIX_ANTHROPIC_MODEL"), "single value")
                self.assertEqual(os.environ.get("SLOPFIX_GEMINI_MODEL"), "plain_value")
                self.assertEqual(os.environ.get("OPENAI_API_KEY"), "from_shell")

    def test_load_dotenv_missing_file_returns_zero(self) -> None:
        from slopfix.llm import load_dotenv

        self.assertEqual(load_dotenv("/nonexistent/slopfix-missing/.env"), 0)


if __name__ == "__main__":
    unittest.main()
