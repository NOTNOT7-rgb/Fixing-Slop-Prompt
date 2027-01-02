"""Mocked unit tests for slopfix.llm (zero network access, no real API keys)."""

from __future__ import annotations

import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from slopfix.analyzer import analyze_prompt
from slopfix.llm import (
    _call_anthropic,
    _call_gemini,
    _call_openai,
    _extract_json_object,
    _merge_spec,
    refine_with_llm,
)


def _mock_http_response(payload: dict | str) -> mock.MagicMock:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    resp = mock.MagicMock()
    resp.read.return_value = raw.encode("utf-8")
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _http_error(code: int, reason: str, body: dict | str = "") -> urllib.error.HTTPError:
    raw = body if isinstance(body, str) else json.dumps(body)
    return urllib.error.HTTPError(
        url="https://api.example.com/v1/test",
        code=code,
        msg=reason,
        hdrs=mock.MagicMock(),
        fp=io.BytesIO(raw.encode("utf-8")),
    )


class TestExtractJsonObject(unittest.TestCase):
    def test_plain_json_object(self) -> None:
        result = _extract_json_object('{"summary": "Fix auth bug", "task_type": "bugfix"}')
        self.assertEqual(result["summary"], "Fix auth bug")

    def test_fenced_json_block(self) -> None:
        text = '```json\n{"summary": "Add cache", "risk_level": "medium"}\n```'
        result = _extract_json_object(text)
        self.assertEqual(result, {"summary": "Add cache", "risk_level": "medium"})

    def test_trailing_prose(self) -> None:
        text = '{"summary": "Refactor parser"}\nHope this helps with your spec!'
        result = _extract_json_object(text)
        self.assertEqual(result["summary"], "Refactor parser")

    def test_multiple_json_objects_rejected(self) -> None:
        text = '{"summary": "First spec"}\n{"summary": "Second spec"}'
        with self.assertRaises(RuntimeError):
            _extract_json_object(text)

    def test_no_json_object_raises_runtime_error(self) -> None:
        with self.assertRaises(RuntimeError):
            _extract_json_object("no json anywhere here")


class TestMergeSpec(unittest.TestCase):
    def test_preserves_offline_fields_when_llm_omits_them(self) -> None:
        original = analyze_prompt("fix login bug in src/auth.py")
        merged = _merge_spec(original, {"summary": "Diagnose and fix login failure."})
        self.assertEqual(merged.summary, "Diagnose and fix login failure.")
        self.assertEqual(merged.raw_prompt, original.raw_prompt)
        self.assertEqual(merged.intent, original.intent)
        self.assertEqual(merged.task_type, original.task_type)
        self.assertEqual(merged.requirements, original.requirements)
        self.assertEqual(merged.constraints, original.constraints)
        self.assertEqual(merged.files_mentioned, original.files_mentioned)
        self.assertEqual(merged.risk_level, original.risk_level)

    def test_ignores_invalid_task_type_and_risk_level(self) -> None:
        original = analyze_prompt("fix login bug in src/auth.py")
        merged = _merge_spec(
            original,
            {"task_type": "invalid-type", "risk_level": "extreme", "requirements": []},
        )
        self.assertEqual(merged.task_type, original.task_type)
        self.assertEqual(merged.risk_level, original.risk_level)
        self.assertEqual(merged.requirements, original.requirements)


class TestLLMProvidersMocked(unittest.TestCase):
    def _sample_spec(self):
        return analyze_prompt("fix login bug in src/auth.py")

    def _refined_json(self) -> str:
        return json.dumps(
            {
                "summary": "Fix authentication failure in src/auth.py.",
                "task_type": "bugfix",
                "risk_level": "high",
                "requirements": ["Reproduce login failure", "Apply minimal fix"],
            }
        )

    def test_openai_happy_path_via_refine(self) -> None:
        api_body = {"choices": [{"message": {"content": self._refined_json()}}]}
        with (
            mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake"}, clear=True),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                return_value=_mock_http_response(api_body),
            ) as m,
        ):
            refined = refine_with_llm(self._sample_spec(), provider="openai")
        self.assertEqual(refined.summary, "Fix authentication failure in src/auth.py.")
        self.assertEqual(refined.requirements, ["Reproduce login failure", "Apply minimal fix"])
        self.assertTrue(m.called)

    def test_anthropic_happy_path_via_refine(self) -> None:
        api_body = {"content": [{"type": "text", "text": self._refined_json()}]}
        with (
            mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-fake"}, clear=True),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                return_value=_mock_http_response(api_body),
            ),
        ):
            refined = refine_with_llm(self._sample_spec(), provider="anthropic")
        self.assertEqual(refined.summary, "Fix authentication failure in src/auth.py.")
        self.assertEqual(refined.risk_level, "high")

    def test_gemini_happy_path_via_refine(self) -> None:
        api_body = {
            "candidates": [{"content": {"parts": [{"text": self._refined_json()}]}}]
        }
        with (
            mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIza-fake"}, clear=True),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                return_value=_mock_http_response(api_body),
            ),
        ):
            refined = refine_with_llm(self._sample_spec(), provider="gemini")
        self.assertEqual(refined.summary, "Fix authentication failure in src/auth.py.")

    def test_direct_provider_helpers(self) -> None:
        openai_body = {"choices": [{"message": {"content": '{"summary": "o"}'}}]}
        anthropic_body = {"content": [{"type": "text", "text": '{"summary": "a"}'}]}
        gemini_body = {"candidates": [{"content": {"parts": [{"text": '{"summary": "g"}'}]}}]}
        with mock.patch(
            "urllib.request.OpenerDirector.open",
            return_value=_mock_http_response(openai_body),
        ):
            self.assertEqual(_call_openai("prompt", "k", "m", 5), '{"summary": "o"}')
        with mock.patch(
            "urllib.request.OpenerDirector.open",
            return_value=_mock_http_response(anthropic_body),
        ):
            self.assertEqual(_call_anthropic("prompt", "k", "m", 5), '{"summary": "a"}')
        with mock.patch(
            "urllib.request.OpenerDirector.open",
            return_value=_mock_http_response(gemini_body),
        ):
            self.assertEqual(_call_gemini("prompt", "k", "m", 5), '{"summary": "g"}')

    def test_http_400_401_429_surface_clear_errors(self) -> None:
        cases = [
            (400, "Bad Request", {"error": {"message": "unknown model"}}, "400"),
            (401, "Unauthorized", {"error": {"message": "invalid key"}}, "401"),
            (429, "Too Many Requests", {"error": {"message": "quota hit"}}, "429"),
        ]
        for code, reason, body, expected_token in cases:
            with self.subTest(code=code):
                err = _http_error(code, reason, body)
                with (
                    mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake"}, clear=True),
                    mock.patch("urllib.request.OpenerDirector.open", side_effect=err),
                    self.assertRaises(RuntimeError) as ctx,
                ):
                    refine_with_llm(self._sample_spec(), provider="openai")
                self.assertIn(expected_token, str(ctx.exception))
                self.assertIn(body["error"]["message"], str(ctx.exception))
                self.assertNotIn("sk-test-fake", str(ctx.exception))

    def test_malformed_json_http_body_raises_clean_runtime_error(self) -> None:
        with (
            mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake"}, clear=True),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                return_value=_mock_http_response("not-json{{{"),
            ),
            self.assertRaises(RuntimeError) as ctx,
        ):
            refine_with_llm(self._sample_spec(), provider="openai")
        self.assertIn("non-json", str(ctx.exception).lower())

    def test_model_env_override_used_in_payload(self) -> None:
        captured: dict = {}

        def fake_open(_self, req, timeout=30):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _mock_http_response(
                {"choices": [{"message": {"content": self._refined_json()}}]}
            )

        with (
            mock.patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "sk-test-fake", "SLOPFIX_OPENAI_MODEL": "custom-model-x"},
                clear=True,
            ),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                side_effect=fake_open,
                autospec=True,
            ),
        ):
            refine_with_llm(self._sample_spec(), provider="openai")
        self.assertEqual(captured["body"]["model"], "custom-model-x")
