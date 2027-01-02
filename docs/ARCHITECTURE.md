# Architecture

`slopfix` is structured as a small, linear compiler pipeline implemented in pure Python 3.11+ standard library modules. It turns unstructured natural-language prompts into a typed intermediate representation (`PromptSpec`), optionally refines that representation with an LLM, and renders target-specific output for coding agents, CLI handoff, or MCP clients.

---

## Pipeline

```mermaid
flowchart LR
    A["Raw Slop Prompt"] --> B["Analyzer (analyzer.py)"]
    R["Optional Repo Inspector (inspect_repo)"] --> B
    B --> C["PromptSpec (schema.py)"]
    C --> D{"--llm enabled?"}
    D -- "No" --> F["Target Formatter (formatters.py)"]
    D -- "Yes" --> E["Optional LLM Refiner (llm.py)"]
    E --> F
    F --> G["TranslatedPrompt"]
    G --> H["CLI Output / Interactive Wizard (cli.py)"]
    G --> I["Handoff: File / Clipboard / Subprocess (handoff.py)"]
    G --> J["MCP Server (mcp_server.py)"]
```

1. **Analyze**: `analyze_prompt()` strips filler/hedging phrases, splits inline constraint tails out of mixed clauses without duplicating them across Requirements and Constraints, classifies `task_type`, extracts file paths and mentioned technologies, synthesizes concrete `acceptance_criteria`, flags `ambiguities` (returning 3 concrete clarifying questions for ultra-vague prompts), records sensible `assumptions`, and assigns `risk_level`.
2. **Inspect (optional)**: When `repo_path` is provided, `inspect_repo()` safely reads top-level project manifests (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, etc.), test runner hints, git branch metadata, and prompt-matched repository files/symbols into `context_hints`.
3. **Refine (optional)**: When `--llm` is explicitly passed, `refine_with_llm()` enforces `MAX_PROMPT_CHARS`, wraps the serialized `PromptSpec` inside `<untrusted_spec>...</untrusted_spec>` tags with data-only security instructions, and calls OpenAI-compatible, Anthropic, or Gemini APIs over `urllib.request`. Default model IDs can be overridden with `SLOPFIX_OPENAI_MODEL`, `SLOPFIX_ANTHROPIC_MODEL`, or `SLOPFIX_GEMINI_MODEL`.
4. **Format**: `format_prompt()` resolves the target name or alias to an `AgentTarget` and renders an idiomatic prompt string inside a `TranslatedPrompt`, neutralizing untrusted user input with `_md_safe()` (for Markdown/plain formatters) or `_xml_safe()` (for Claude Code XML output).
5. **Deliver**: Results are printed to stdout (with a one-line mode notice on stderr), serialized with `--json`, written to disk, copied to clipboard, handed off to a CLI agent (dry-run by default; `stdin` preferred when `supports_stdin=True`), or returned via stdio MCP.

---

## Module Map

All source modules live in `src/slopfix/`:

| Module | Responsibility |
| --- | --- |
| `schema.py` | Pure dataclasses (`PromptSpec`, `AgentTarget`, `TranslatedPrompt`), each with a JSON-serializable `.to_dict()` method, plus the shared `MAX_PROMPT_CHARS` (`16_000`) input size guard. |
| `analyzer.py` | Deterministic slop-to-spec compiler (`analyze_prompt`) and safe repository metadata/symbol detector (`inspect_repo`). |
| `llm.py` | Pure-stdlib `.env` auto-loader (`load_dotenv`, using `os.environ.setdefault()`), optional LLM refinement (`refine_with_llm`), HTTPS enforcement on non-local `OPENAI_BASE_URL`, actionable HTTP 400/401/429 error parsing, and provider detection (`list_available_providers`) without leaking secret values. |
| `formatters.py` | `TARGETS` registry, case-insensitive alias resolution (`resolve_target`), listing (`list_targets`), spoofing guards (`_md_safe`, `_xml_safe`), and per-agent prompt renderers (`format_prompt`). |
| `handoff.py` | Safe delivery helpers: `build_handoff_command` (respecting `supports_stdin`), `write_prompt_file`, `copy_to_clipboard`, and dry-run-by-default `dispatch_to_agent(..., timeout=120)`. |
| `mcp_server.py` | Lightweight stdio JSON-RPC 2.0 MCP server (`run_stdio_server`) exposing `translate_slop_prompt`, `analyze_slop_prompt`, and `list_agent_targets`, with `repo_path` restricted via `SLOPFIX_ALLOWED_REPOS` (or `Path.cwd().resolve()` by default) using `Path.resolve().is_relative_to(...)`. |
| `cli.py` | `argparse` entrypoint (`main`) loading `.env`, enforcing `MAX_PROMPT_CHARS` on bounded stdin reads, running the interactive 3-question beginner wizard when invoked with no args on a TTY, printing stderr mode notices, and implementing `translate`, `analyze`, `targets`, `providers`, and `mcp`. |
| `__init__.py` | Package version and convenient re-exports for library consumers (`MAX_PROMPT_CHARS`, `load_dotenv`, etc.). |
| `__main__.py` | Module entrypoint enabling `python3 -m slopfix`. |

---

## Adding a New Agent Formatter

To add a new agent target in `src/slopfix/formatters.py`, always pass user-derived text through `_md_safe()` (for Markdown/plain targets) or `_xml_safe()` (for XML-delimited targets) so untrusted prompts cannot spoof section headers or closing tags:

```python
TARGETS["my-agent"] = AgentTarget(
    name="my-agent",
    display_name="My Agent",
    aliases=("myagent",),
    description="Concise prompt tailored for My Agent.",
    output_format="markdown",
    cli_command=["my-agent", "-p"],  # or None if copy/paste / MCP only
    supports_stdin=True,
    best_for="Targeted edits with explicit verification",
)

def _format_my_agent(spec: PromptSpec) -> str:
    goal = _md_safe(spec.summary or spec.intent)
    reqs = _bullets([_md_safe(r) for r in spec.requirements])
    checks = _checklist([_md_safe(c) for c in spec.acceptance_criteria])
    return f"## Goal\n{goal}\n\n## Changes\n{reqs}\n\n## Verify\n{checks}"
```

Then wire `"my-agent": _format_my_agent` into `_FORMATTERS` inside `src/slopfix/formatters.py`. Because `resolve_target()`, `list_targets()`, the CLI `targets` command, and the MCP `list_agent_targets` tool all read from `TARGETS`, the new agent is automatically available everywhere.

---

## Design Principles

- **Zero required dependencies**: Pure Python 3.11+ stdlib keeps installation instant, auditing trivial, and compatibility high across dev containers and CI environments.
- **Deterministic baseline**: The core compiler produces repeatable specs offline with zero latency or token cost. LLM refinement is strictly opt-in.
- **Typed intermediate representation**: Separating `PromptSpec` extraction from target rendering avoids N×M prompt conversion logic and keeps every formatter concise and testable.
- **Strict safety by default**:
  - `dispatch_to_agent()` defaults to `execute=False` (dry-run) and enforces a subprocess `timeout`.
  - Subprocess calls never use `shell=True`.
  - User-derived strings are escaped via `_md_safe()` / `_xml_safe()` and wrapped in `<untrusted_spec>` tags when sent to an LLM.
  - `OPENAI_BASE_URL` requires `https://` except for `localhost`, `127.0.0.1`, and `::1`.
  - MCP `repo_path` inspection is bounded by `SLOPFIX_ALLOWED_REPOS` (defaulting to the current working directory) via `Path.resolve().is_relative_to(...)`.
  - `load_dotenv()` uses `os.environ.setdefault()` and never prints, logs, or embeds API keys in prompts or errors.
