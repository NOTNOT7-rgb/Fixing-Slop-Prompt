# Fixing-Slop-Prompt (`slopfix`)

Translate vague, messy "slop prompts" into crisp, structured, high-signal technical specifications tailored for modern coding agents.

- **Zero required dependencies** — pure Python 3.11+ standard library.
- **Deterministic by default** — instant offline translation with optional LLM refinement.
- **Repo-aware** — optionally inspects your repository to attach stack, test runner, and git branch hints.
- **Agent-native formatting** — distinct, idiomatic output for 9 coding agents.
- **Safe-by-default handoff** — dry-run by default, no `shell=True`, never prints or leaks API secrets.
- **CLI + Library + MCP Server** — use it from the terminal, import it in Python, or wire it into your agent via stdio MCP.

---

## Before & After

**Before (slop):**

```text
bro plz fix my login bug its kinda broken in src/auth.py somehow just make it work asap
```

**After (`slopfix translate ... -t claude-code`):**

```xml
<objective>
Fix the broken login flow in src/auth.py.
</objective>

<context>
- Task type: bugfix
- Risk level: medium
- Files mentioned: src/auth.py
</context>

<requirements>
- Reproduce and diagnose the login failure in src/auth.py.
- Implement the minimal root-cause fix without regressing valid auth flows.
- Preserve existing API contracts and error semantics.
</requirements>

<constraints>
- Keep changes minimal and scoped to the task.
- Do not introduce unrelated refactors or new dependencies.
</constraints>

<verification>
- Verify the previously failing login scenario now passes.
- Run the relevant unit/integration tests for authentication.
</verification>

<open_questions>
- What exact error message, HTTP status, or stack trace occurs on login?
- Are there specific user roles, token states, or edge cases affected?
</open_questions>
```

The same prompt formatted for **Antigravity** (`-t antigravity`) produces a structured task brief with `Objective`, `Repository Context`, `Step-by-Step Plan`, `Requirements`, `Constraints & Guardrails`, `Verification & Acceptance Criteria`, and `Open Questions / Assumptions`. See [examples/slop_prompts.md](examples/slop_prompts.md) for more end-to-end examples.

---

## Supported Agents

| Target | Aliases | Output Format | Default CLI Command | Best For |
| --- | --- | --- | --- | --- |
| `claude-code` | `claude`, `cc` | XML-tagged spec | `claude -p` | Agentic execution with explicit sections and verification |
| `antigravity` | `agy`, `antigravity-ide` | Structured task brief | `agy` / copy-paste | Multi-step planning, guardrails, and clear acceptance criteria |
| `codex` | `openai-codex`, `codex-cli` | Imperative test-driven spec | `codex exec` | Concise, action-first CLI runs |
| `cursor` | `cursor-agent` | Workspace-anchored Markdown | — | IDE edits with file references and minimal-diff guidance |
| `windsurf` | `cascade` | Cascade structured Markdown | — | Explicit context, edits, and verification steps |
| `aider` | — | Direct edit instruction | `aider --message` | Fast, file-targeted edits in a git repo |
| `gemini-cli` | `gemini` | Structured Markdown | `gemini -p` | Clean sectioned prompts for terminal workflows |
| `copilot` | `github-copilot`, `copilot-cli` | Compact prompt | `gh copilot suggest` | Focused, high-signal snippets and CLI suggestions |
| `generic` | `markdown`, `md` | Universal Markdown spec | — | Sharing specs in issues, PRs, or any other tool |

---

## Quickstart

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
| `slopfix translate [prompt]` | Compile a raw prompt into a target-specific agent prompt. Reads from stdin when `prompt` is omitted or `-`. |
| `slopfix analyze [prompt]` | Inspect the intermediate `PromptSpec` (intent, task type, files, criteria, ambiguities, assumptions, risk). |
| `slopfix targets` | List all supported agent targets and aliases. |
| `slopfix providers` | Show which optional LLM providers are configured via environment variables (never prints secret values). |
| `slopfix mcp` | Start the pure-stdlib stdio JSON-RPC 2.0 MCP server. |

### Flags

- `-t`, `--target <agent>` — Target formatter name or alias (default: `claude-code` or `generic`, depending on subcommand).
- `--repo <PATH>` — Inspect a local repository to enrich `context_hints` (name, detected languages/frameworks, test runner hint, git branch).
- `--llm` — Run optional LLM refinement on the deterministic `PromptSpec`.
- `--provider <NAME>` — Force a specific LLM provider (`openai`, `anthropic`, `gemini`).
- `--model <NAME>` — Override the default model for the chosen LLM provider.
- `--json` — Emit structured JSON output instead of plain text/Markdown.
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

`slopfix` works completely offline using its deterministic rule-based analyzer. If you want an extra polish pass with `--llm`, set one of these environment variables:

| Provider | Environment Variables | Notes |
| --- | --- | --- |
| OpenAI / compatible | `OPENAI_API_KEY` (+ optional `OPENAI_BASE_URL`) | Works with OpenAI and any OpenAI-compatible endpoint (e.g., Ollama, vLLM, OpenRouter). |
| Anthropic | `ANTHROPIC_API_KEY` | Calls the Anthropic Messages API over stdlib `urllib.request`. |
| Gemini | `GEMINI_API_KEY` | Calls the Gemini `generateContent` API over stdlib `urllib.request`. |

If `--llm` is requested without an available API key, `slopfix` fails loudly with a clear error message instead of silently degrading or leaking secrets.

---

## MCP Server Integration

`slopfix mcp` exposes three tools over stdio JSON-RPC 2.0 (protocol version `2024-11-05`):

- `translate_slop_prompt(raw_prompt, target="claude-code", repo_path=None)`
- `analyze_slop_prompt(raw_prompt, repo_path=None)`
- `list_agent_targets()`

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
- **No `shell=True`**: All subprocess invocations (clipboard utilities and agent handoff commands) pass argument lists directly.
- **Binary checks first**: Before executing, `shutil.which` verifies the target CLI exists on `PATH` and returns a clean error if missing.
- **Secret hygiene**: `providers` and `llm.py` inspect environment variable presence only and never print, log, or embed API keys in prompts or errors.

---

## Documentation & Examples

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Pipeline diagram, module map, and guide to adding new agent formatters.
- [examples/slop_prompts.md](examples/slop_prompts.md) — Real-world slop prompts translated for Claude Code, Antigravity, and Codex.

## License

MIT — see [LICENSE](LICENSE).
