"""Deterministic stdlib property-based fuzz tests for security-sensitive helpers."""

from __future__ import annotations

import os
import random
import string
import time
import unittest

from slopfix.analyzer import _assess_risk_level, _extract_files
from slopfix.llm import _clean_str_list, _extract_json_object, _redact_secrets

FUZZ_ITERS = int(os.environ.get("SLOPFIX_FUZZ_COUNT", "2000"))
MAX_CALL_SECONDS = 0.1


def _rand_str(rng: random.Random, alphabet: str, max_len: int) -> str:
    n = rng.randint(0, max_len)
    return "".join(rng.choice(alphabet) for _ in range(n))


class TestFuzz(unittest.TestCase):
    def test_fuzz_extract_files(self) -> None:
        rng = random.Random(20270102)
        alphabet = string.ascii_letters + string.digits + "./\\_-: \n\t"
        slowest = 0.0
        for _ in range(FUZZ_ITERS):
            sample = _rand_str(rng, alphabet, 250)
            start = time.perf_counter()
            result = _extract_files(sample)
            elapsed = time.perf_counter() - start
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, MAX_CALL_SECONDS, f"_extract_files took {elapsed:.4f}s")
            self.assertIsInstance(result, list)
            self.assertTrue(all(isinstance(item, str) for item in result))
        print(f"\n[fuzz] _extract_files: {FUZZ_ITERS} iters, slowest={slowest * 1000:.3f}ms")

    def test_fuzz_extract_json_object(self) -> None:
        rng = random.Random(20270103)
        alphabet = '{}[]":, \n\tabc123\\`'
        slowest = 0.0
        for _ in range(FUZZ_ITERS):
            sample = _rand_str(rng, alphabet, 200)
            start = time.perf_counter()
            try:
                result = _extract_json_object(sample)
                self.assertIsInstance(result, dict)
            except RuntimeError:
                pass
            elapsed = time.perf_counter() - start
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, MAX_CALL_SECONDS, f"_extract_json_object took {elapsed:.4f}s")
        print(f"\n[fuzz] _extract_json_object: {FUZZ_ITERS} iters, slowest={slowest * 1000:.3f}ms")

    def test_fuzz_redact_secrets(self) -> None:
        rng = random.Random(20270104)
        alphabet = string.ascii_letters + string.digits + ":=/@._- \n"
        slowest = 0.0
        for _ in range(FUZZ_ITERS):
            base = _rand_str(rng, alphabet, 120)
            # Inject known secret patterns
            tok = "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(20))
            kind = rng.randint(0, 4)
            if kind == 0:
                injected = f"sk-{tok}"
                must_hide = injected
            elif kind == 1:
                injected = f"AIza{tok}"
                must_hide = injected
            elif kind == 2:
                injected = f"Bearer {tok}"
                must_hide = tok
            elif kind == 3:
                injected = f"api_key={tok}"
                must_hide = tok
            else:
                injected = f"https://u{tok[:6]}:p{tok[6:]}@example.com/v1"
                must_hide = f"p{tok[6:]}"
            sample = f"{base} {injected} {base[:20]}"

            start = time.perf_counter()
            out = _redact_secrets(sample)
            elapsed = time.perf_counter() - start
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, MAX_CALL_SECONDS, f"_redact_secrets took {elapsed:.4f}s")
            self.assertNotIn(must_hide, out, f"Failed to redact {must_hide!r} in {out!r}")
            # Idempotence
            self.assertEqual(_redact_secrets(out), out)
        print(f"\n[fuzz] _redact_secrets: {FUZZ_ITERS} iters, slowest={slowest * 1000:.3f}ms")

    def test_fuzz_assess_risk_level(self) -> None:
        rng = random.Random(20270105)
        words = [
            "fix", "add", "update", "auth", "token", "deploy", "migrate",
            "product", "author", "tokenizer", "button", "css", "readme",
            "decrypt", "deleted", "unauthorised", "schema", "prod", "typo",
        ]
        task_types = ["bugfix", "feature", "refactor", "test", "docs", "review", "infra", "research"]
        slowest = 0.0
        for _ in range(FUZZ_ITERS):
            count = rng.randint(0, 20)
            prompt = " ".join(rng.choice(words) for _ in range(count))
            tt = rng.choice(task_types)
            start = time.perf_counter()
            risk = _assess_risk_level(prompt, prompt, tt)
            elapsed = time.perf_counter() - start
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, MAX_CALL_SECONDS, f"_assess_risk_level took {elapsed:.4f}s")
            self.assertIn(risk, {"low", "medium", "high"})
        print(f"\n[fuzz] _assess_risk_level: {FUZZ_ITERS} iters, slowest={slowest * 1000:.3f}ms")

    def test_fuzz_clean_str_list(self) -> None:
        rng = random.Random(20270106)
        slowest = 0.0
        for _ in range(FUZZ_ITERS):
            mode = rng.randint(0, 3)
            if mode == 0:
                val: object = [
                    rng.choice(["x" * rng.randint(0, 700), 123, None, {"a": 1}, "  "])
                    for _ in range(rng.randint(0, 80))
                ]
            elif mode == 1:
                val = "not a list"
            elif mode == 2:
                val = None
            else:
                val = {"k": "v"}

            start = time.perf_counter()
            out = _clean_str_list(val, ["fallback"])
            elapsed = time.perf_counter() - start
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, MAX_CALL_SECONDS, f"_clean_str_list took {elapsed:.4f}s")
            self.assertIsInstance(out, list)
            self.assertGreaterEqual(len(out), 1)
            self.assertLessEqual(len(out), 50)
            for item in out:
                self.assertIsInstance(item, str)
                self.assertGreater(len(item), 0)
                self.assertLessEqual(len(item), 500)
        print(f"\n[fuzz] _clean_str_list: {FUZZ_ITERS} iters, slowest={slowest * 1000:.3f}ms")


if __name__ == "__main__":
    unittest.main()
