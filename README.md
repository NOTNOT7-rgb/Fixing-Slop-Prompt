# Fixing-Slop-Prompt (`slopfix`)

[![CI](https://github.com/NOTNOT7-rgb/Fixing-Slop-Prompt/actions/workflows/ci.yml/badge.svg)](https://github.com/NOTNOT7-rgb/Fixing-Slop-Prompt/actions/workflows/ci.yml)

Translate vague, messy "slop prompts" into crisp, structured, high-signal technical specifications tailored for modern coding agents.

- **Zero required dependencies** — pure Python 3.11+ standard library.
- **Deterministic by default** — instant offline scaffold with optional AI rewrite via `--llm`.
- **Repo-aware** — optionally inspects your repository to attach stack, test runner, and git branch hints.
- **Agent-native formatting** — distinct, idiomatic output for 9 coding agents.
- **Safe-by-default handoff** — dry-run by default, no `shell=True`, never prints or leaks API secrets.
- **CLI + Library + MCP Server** — use it from the terminal, import it in Python, or wire it into your agent via stdio MCP.

---

## Before & After

**Before (raw slop prompt):**

```text
bro plz fix my login bug its kinda broken in src/auth.py somehow just make it work asap
```

`slopfix` has two modes so beginners immediately know what they get with and without an API key:

### 1. Offline Scaffold (deterministic, no API key)

Exact output from:

```bash
PYTHONPATH=src python3 -m slopfix translate "bro plz fix my login bug its kinda broken in src/auth.py somehow just make it work asap" -t claude-code
```

`stderr` notice:

```text
[mode: offline deterministic template — pass --llm for AI rewrite]
```

`stdout`:

```xml
<objective>
  Fix my login bug its broken in src/auth.py
</objective>

<context>
  - Task type: bugfix
  - Risk level: high
  - Files mentioned: src/auth.py
  - Scope: Primary files: src/auth.py; Identify root cause, apply targeted fix, and add regression coverage
</context>

<requirements>
  - Inspect `src/auth.py` and isolate the root cause of the reported failure.
  - Apply a minimal, targeted fix in `src/auth.py` and add regression coverage.
</requirements>

<constraints>
  - Keep changes minimal, focused, and scoped to the task.
  - Do not introduce breaking changes to existing public interfaces unless explicitly requested.
</constraints>

<verification>
  - Root cause of the reported issue is identified and clearly explained.
  - The bug is resolved with a minimal fix and no unrelated modifications.
  - A regression test reproduces the failure before the fix and passes after.
  - Changes are strictly focused on src/auth.py (and directly related tests).
  - Relevant automated tests and checks pass without errors.
</verification>

<open_questions>
  - Clarify: Contains vague phrasing without concrete failure details or target state (specify expected vs. actual behavior).
  - Clarify: No error message, reproduction steps, or trigger condition provided for the bug.
  - Assumption: Follow existing repository architecture, naming, and style conventions.
  - Assumption: Keep changes self-contained and avoid introducing unnecessary dependencies.
  - Assumption: Prefer reproducing the issue locally before applying a fix.
</open_questions>
```

### 2. AI Rewrite (`--llm`, illustrative example)

Passing `--llm` with a configured provider refines the intermediate `PromptSpec` into cleaner prose and tighter engineering steps before rendering:

`stderr` notice:

```text
[mode: LLM-refined via openai]
```

Illustrative `stdout` excerpt:

```xml
<objective>
  Diagnose and fix the broken login flow in src/auth.py with minimal, targeted changes.
</objective>

<requirements>
  - Reproduce the login failure path in src/auth.py and identify the root cause.
  - Implement a minimal fix that restores expected authentication behavior.
  - Add a regression test covering the previously failing login scenario.
</requirements>
```

See [examples/slop_prompts.md](examples/slop_prompts.md) for more end-to-end examples across Claude Code, Antigravity, and Codex.

---

## Supported Agents

| Target | Aliases | Output Format | Default CLI Command | Best For |
| --- | --- | --- | --- | --- |
| `claude-code` | `claude`, `cc` | XML-tagged spec | `claude -p` (stdin) | Agentic execution with explicit sections and verification |
| `antigravity` | `agy`, `antigravity-ide` | Structured task brief | copy-paste / MCP | Multi-step planning, guardrails, and clear acceptance criteria |
| `codex` | `openai-codex`, `codex-cli` | Imperative test-driven spec | `codex exec` (stdin) | Concise, action-first CLI runs |
| `cursor` | `cursor-agent` | Workspace-anchored Markdown | — | IDE edits with file references and minimal-diff guidance |
| `windsurf` | `cascade` | Cascade structured Markdown | — | Explicit context, edits, and verification steps |
| `aider` | — | Direct edit instruction | `aider --message` | Fast, file-targeted edits in a git repo |
| `gemini-cli` | `gemini` | Structured Markdown | `gemini -p` (stdin) | Clean sectioned prompts for terminal workflows |
| `copilot` | `github-copilot`, `copilot-cli` | Compact prompt | `gh copilot suggest` | Focused, high-signal snippets and CLI suggestions |
| `generic` | `markdown`, `md` | Universal Markdown spec | — | Sharing specs in issues, PRs, or any other tool |

---

## Quickstart

### Interactive beginner mode (no arguments)

Running `slopfix` with no arguments launches a quick 3-question interactive prompt in your terminal (task, target agent defaulting to `claude-code`, and optional repo path). When run non-interactively (not a TTY), it prints a friendly welcome with starter commands.

```bash
slopfix
```

### Run directly without installing

```bash
PYTHONPATH=src python3 -m slopfix translate "bro plz fix my login bug its broken in src/auth.py" -t claude-code
```

### Editable install

```bash
pip install -e .
slopfix translate "bro plz fix my login bug its broken in src/auth.py" -t claude-code
```

### Pipe from stdin

```bash
echo "kinda wanna refactor payments.py its messy, add tests too" | slopfix translate -t codex
```

---

## CLI Reference

| Command | Description |
| --- | --- |
| `slopfix` | Launch the interactive 3-question beginner wizard (TTY) or print quickstart commands (non-TTY). |
| `slopfix translate [prompt]` | Compile a raw prompt into a target-specific agent prompt. Reads from stdin when `prompt` is omitted or `-`. Always prints a one-line mode notice to `stderr`. |
| `slopfix analyze [prompt]` | Inspect the intermediate `PromptSpec` (intent, task type, files, criteria, ambiguities, assumptions, risk). |
| `slopfix targets` | List all supported agent targets and aliases. |
| `slopfix providers` | Show which optional LLM providers are configured via environment variables (never prints secret values). |
| `slopfix mcp` | Start the pure-stdlib stdio JSON-RPC 2.0 MCP server. |

### Flags

- `-t`, `--target <agent>` — Target formatter name or alias (always defaults to `claude-code`).
- `--repo <PATH>` — Inspect a local repository to enrich `context_hints` (name, detected languages/frameworks, test runner hint, git branch).
- `--llm` — Run optional LLM refinement on the deterministic `PromptSpec`.
- `--provider <NAME>` — Force a specific LLM provider (`openai`, `anthropic`, `gemini`). Requires `--llm`; exits non-zero without it.
- `--model <NAME>` — Override the default model for the chosen LLM provider. Requires `--llm`; exits non-zero without it.
- `--json` — Emit structured JSON output instead of plain text/Markdown (mode notice goes to `stderr` so `stdout` stays valid JSON).
- `--out <FILE>` — Write the formatted prompt to a file (creates parent directories as needed).
- `--copy` — Best-effort copy to system clipboard (`pbcopy`, `wl-copy`, `xclip`, or `xsel`).
- `--run` — Hand off the formatted prompt to the target agent CLI (only when the target has a CLI command and binary on `PATH`).

### Common examples

```bash
# Translate with repository inspection and write to a file
slopfix translate "add rate limiting to /api/login" -t antigravity --repo . --out .slopfix/rate-limit.md

# Inspect the structured spec as JSON
slopfix analyze "make dashboard faster somehow" --repo . --json

# Copy a formatted Cursor prompt to clipboard
slopfix translate "clean up duplicated validation in user.ts" -t cursor --copy

# Translate and optionally refine via configured LLM provider
slopfix translate "add webhook retries with backoff" -t codex --llm

# Check configured providers and available targets
slopfix providers
slopfix targets --json
```

---

## Optional LLM Refinement

`slopfix` works completely offline using its deterministic rule-based analyzer. To enable optional AI rewrites with `--llm`, copy `.env.example` to `.env` (gitignored; automatically loaded via pure-stdlib `load_dotenv()`, without overriding existing shell env vars) and configure one of these providers:

| Provider | Environment Variables | Notes |
| --- | --- | --- |
| OpenAI / compatible | `OPENAI_API_KEY` (+ optional `OPENAI_BASE_URL`, `SLOPFIX_OPENAI_MODEL`) | Works with OpenAI and any OpenAI-compatible endpoint (HTTPS required except `localhost`, `127.0.0.1`, `::1`, e.g., Ollama). |
| Anthropic | `ANTHROPIC_API_KEY` (+ optional `SLOPFIX_ANTHROPIC_MODEL`) | Calls the Anthropic Messages API over stdlib `urllib.request`. |
| Gemini | `GEMINI_API_KEY` (+ optional `SLOPFIX_GEMINI_MODEL`) | Calls the Gemini `generateContent` API over stdlib `urllib.request`. |

If `--llm` is requested without an available API key, `slopfix` fails loudly with a clear error message instead of silently degrading or leaking secrets.

`load_dotenv()` only loads allowlisted keys (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `SLOPFIX_OPENAI_MODEL`, `ANTHROPIC_API_KEY`, `SLOPFIX_ANTHROPIC_MODEL`, `GEMINI_API_KEY`, `SLOPFIX_GEMINI_MODEL`, `SLOPFIX_ALLOWED_REPOS`), and warns on `stderr` for non-default `OPENAI_BASE_URL` values, unsupported `SLOPFIX_*` keys, or `.env` symlinks pointing outside the current directory.

`--provider` and `--model` require `--llm`. Without `--llm`, `slopfix translate` exits non-zero with an error. The flags are no longer silently ignored.

---

## MCP Server Integration

`slopfix mcp` exposes three tools over stdio JSON-RPC 2.0. It negotiates the MCP protocol version: `2025-03-26` and `2024-11-05` are supported, and it falls back to `2024-11-05` when the client requests another version:

- `translate_slop_prompt(raw_prompt, target="claude-code", repo_path=None)`
- `analyze_slop_prompt(raw_prompt, repo_path=None)`
- `list_agent_targets()`

By default, MCP `repo_path` inspection is restricted to the current working directory. Set `SLOPFIX_ALLOWED_REPOS` (path-separator-delimited, see `.env.example`) to explicitly allow additional repository roots.

Add it to your MCP configuration (Claude Code, Antigravity, Cursor, or any MCP client):

```json
{
  "mcpServers": {
    "slopfix": {
      "command": "slopfix",
      "args": ["mcp"]
    }
  }
}
```

If you have not installed the package globally, run it directly with `PYTHONPATH`:

```json
{
  "mcpServers": {
    "slopfix": {
      "command": "python3",
      "args": ["-m", "slopfix", "mcp"],
      "env": {
        "PYTHONPATH": "/path/to/Fixing-Slop-Prompt/src"
      }
    }
  }
}
```

---

## Safe-by-Default Handoff Design

- **Dry-run by default**: `dispatch_to_agent()` returns the resolved command and metadata without executing anything unless `execute=True` (or `--run` on the CLI) is explicitly requested.
- **No `shell=True`**: All subprocess calls (clipboard utilities and agent handoff commands) pass argument lists directly.
- **Binary checks first**: Before executing, `shutil.which` verifies the target CLI exists on `PATH` and returns a clean error if missing.
- **Untrusted input isolation**: User prompts are neutralized against Markdown/XML section spoofing in formatted output and wrapped in `<untrusted_spec>` tags when sent to an LLM.
- **Secret hygiene**: `providers` and `llm.py` inspect environment variable presence only and never print, log, or embed API keys in prompts or errors.

---

## Running Tests

The test suite uses only the stdlib `unittest` runner. Run it from the repo root with `src` on `PYTHONPATH`:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

> **Dev note:** Run `pip install -e .` for local development and testing without setting `PYTHONPATH=src`.

Alternatively, install the package in editable mode first:

```bash
python3 -m pip install -e . --no-deps --no-build-isolation
python3 -m unittest discover -s tests -t .
```

---

## Documentation & Examples

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Pipeline diagram, module map, and guide to adding new agent formatters.
- [examples/slop_prompts.md](examples/slop_prompts.md) — Real-world slop prompts translated for Claude Code, Antigravity, and Codex.

## License

MIT — see [LICENSE](LICENSE).
