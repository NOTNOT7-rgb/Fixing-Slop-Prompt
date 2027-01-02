# Changelog

All notable changes to `slopfix` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-23

### Added
- Zero-dependency pure Python 3.11+ CLI, library, and stdio JSON-RPC 2.0 MCP server (`slopfix`).
- Deterministic slop-to-spec analyzer (`analyze_prompt`) and safe repository inspector (`inspect_repo`).
- Target-specific formatters for 9 coding agents: `claude-code`, `antigravity`, `codex`, `cursor`, `windsurf`, `aider`, `gemini-cli`, `copilot`, and `generic`.
- Optional stdlib-only LLM refinement (`--llm`) supporting OpenAI-compatible endpoints (including local Ollama), Anthropic Messages, and Gemini `generateContent`, plus automatic `.env` loading via `load_dotenv()`.
- Safe-by-default handoff (`dispatch_to_agent` dry-run default, `shell=False`, `supports_stdin` handling, subprocess timeouts).
- Security hardening: `<untrusted_spec>` LLM framing, `MAX_PROMPT_CHARS` guard, HTTPS enforcement for non-local `OPENAI_BASE_URL`, `_md_safe()`/`_xml_safe()` spoofing guards, and `SLOPFIX_ALLOWED_REPOS` allowlist for MCP `repo_path`.
- Interactive 3-question beginner wizard when running `slopfix` with no arguments on a TTY.
- Unit tests, prompt evaluation suite (`tests/evals/`), mocked LLM provider tests, and GitHub Actions CI.

### Known Limitations
- Offline mode uses deterministic heuristics/templates; it does not perform full grammar rewriting. Pass `--llm` with your own API key (or a local Ollama endpoint) for AI-rewritten prose.
- Not yet published to PyPI; install locally with `pip install -e .` or run via `PYTHONPATH=src python3 -m slopfix`.
