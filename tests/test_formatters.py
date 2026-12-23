"""Tests for slopfix.formatters."""

from __future__ import annotations

import json
import unittest

from slopfix.analyzer import analyze_prompt
from slopfix.formatters import TARGETS, format_prompt, list_targets, resolve_target


EXPECTED_TARGETS = (
    "claude-code",
    "antigravity",
    "codex",
    "cursor",
    "windsurf",
    "aider",
    "gemini-cli",
    "copilot",
    "generic",
)


class TestFormatters(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = analyze_prompt(
            "bro plz fix the login bug in src/auth/login.py its broken with Python"
        )

    def test_all_nine_targets_exist(self) -> None:
        for name in EXPECTED_TARGETS:
            self.assertIn(name, TARGETS, f"Missing target {name!r}")
        listed = [t.name for t in list_targets()]
        self.assertEqual(len(listed), 9)
        self.assertEqual(set(listed), set(EXPECTED_TARGETS))

    def test_alias_resolution_and_case_insensitivity(self) -> None:
        alias_map = {
            "claude": "claude-code",
            "cc": "claude-code",
            "CLAUDE-CODE": "claude-code",
            "agy": "antigravity",
            "antigravity-ide": "antigravity",
            "openai-codex": "codex",
            "codex-cli": "codex",
            "cursor-agent": "cursor",
            "cascade": "windsurf",
            "gemini": "gemini-cli",
            "github-copilot": "copilot",
            "copilot-cli": "copilot",
            "markdown": "generic",
            "md": "generic",
        }
        for alias, expected in alias_map.items():
            with self.subTest(alias=alias):
                target = resolve_target(alias)
                self.assertEqual(target.name, expected)

    def test_unknown_target_raises_value_error(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            resolve_target("nonexistent-agent-xyz")
        msg = str(ctx.exception).lower()
        self.assertIn("claude-code", msg)

    def test_format_prompt_tailored_and_distinct(self) -> None:
        outputs: dict[str, str] = {}
        for name in EXPECTED_TARGETS:
            translated = format_prompt(self.spec, target=name)
            self.assertEqual(translated.target, name)
            self.assertIsInstance(translated.prompt, str)
            self.assertTrue(translated.prompt.strip(), f"Empty prompt for {name}")
            self.assertIn("src/auth/login.py", translated.prompt)
            # Ensure JSON serializable
            json.dumps(translated.to_dict())
            outputs[name] = translated.prompt

        # All 9 formatted prompts must be distinct
        self.assertEqual(
            len(set(outputs.values())),
            len(EXPECTED_TARGETS),
            "Expected every agent target to produce distinct formatted output",
        )

        # Agent-specific structural checks
        cc_prompt = outputs["claude-code"]
        for tag in ("<objective>", "<context>", "<requirements>", "<constraints>", "<verification>"):
            self.assertIn(tag, cc_prompt, f"Expected {tag} in claude-code output")

        agy_prompt = outputs["antigravity"].lower()
        self.assertIn("objective", agy_prompt)
        self.assertIn("verification", agy_prompt)

        codex_prompt = outputs["codex"].lower()
        self.assertTrue(
            "spec" in codex_prompt or "objective" in codex_prompt or "task" in codex_prompt
        )
        self.assertIn("verification", codex_prompt)

    def test_format_prompt_resolves_alias(self) -> None:
        translated = format_prompt(self.spec, target="cc")
        self.assertEqual(translated.target, "claude-code")
        self.assertIn("<objective>", translated.prompt)


if __name__ == "__main__":
    unittest.main()
