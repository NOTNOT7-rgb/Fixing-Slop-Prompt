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
    G --> H["CLI Output (cli.py)"]
    G --> I["Handoff: File / Clipboard / Subprocess (handoff.py)"]
    G --> J["MCP Server (mcp_server.py)"]
```

1. **Analyze**: `analyze_prompt()` strips filler/hedging phrases, classifies `task_type`, extracts file paths and mentioned technologies, synthesizes concrete `acceptance_criteria`, flags `ambiguities`, records sensible `assumptions`, and assigns `risk_level`.
2. **Inspect (optional)**: When `repo_path` is provided, `inspect_repo()` safely reads top-level project manifests (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, etc.), test runner hints, and git branch metadata into `context_hints`.
3. **Refine (optional)**: When `--llm` is explicitly passed, `refine_with_llm()` sends the `PromptSpec` to OpenAI-compatible, Anthropic, or Gemini APIs over `urllib.request`, safely parses JSON back into a `PromptSpec`, and merges the improvements.
4. **Format**: `format_prompt()` resolves the target name or alias to an `AgentTarget` and renders an idiomatic prompt string inside a `TranslatedPrompt`.
5. **Deliver**: Results are printed to stdout, serialized with `--json`, written to disk, copied to clipboard, handed off to a CLI agent (dry-run by default), or returned via stdio MCP.

---

## Module Map

All source modules live in `src/slopfix/`:

| Module | Responsibility |
| --- | --- |
| `schema.py` | Pure dataclasses (`PromptSpec`, `AgentTarget`, `TranslatedPrompt`), each with a JSON-serializable `.to_dict()` method. |
| `analyzer.py` | Deterministic slop-to-spec compiler (`analyze_prompt`) and safe repository metadata detector (`inspect_repo`). |
| `llm.py` | Optional stdlib-only LLM refinement (`refine_with_llm`) and provider detection (`list_available_providers`) without leaking secret values. |
| `formatters.py` | `TARGETS` registry, case-insensitive alias resolution (`resolve_target`), listing (`list_targets`), and per-agent prompt renderers (`format_prompt`). |
| `handoff.py` | Safe delivery helpers: `build_handoff_command`, `write_prompt_file`, `copy_to_clipboard`, and dry-run-by-default `dispatch_to_agent`. |
| `mcp_server.py` | Lightweight stdio JSON-RPC 2.0 MCP server (`run_stdio_server`) exposing `translate_slop_prompt`, `analyze_slop_prompt`, and `list_agent_targets`. |
| `cli.py` | `argparse` entrypoint (`main`) implementing `translate`, `analyze`, `targets`, `providers`, and `mcp`. |
| `__init__.py` | Package version and convenient re-exports for library consumers. |
| `__main__.py` | Module entrypoint enabling `python3 -m slopfix`. |

---

## Adding a New Agent Formatter

To add a new agent target in `src/slopfix/formatters.py`:

```python
TARGETS["my-agent"] = AgentTarget(
    name="my-agent",
    display_name="My Agent",
    aliases=("myagent",),
    description="Concise prompt tailored for My Agent.",
    output_format="markdown",
    cli_command=["my-agent", "-p"],  # or None if copy/paste only
    supports_stdin=True,
    best_for="Targeted edits with explicit verification",
)

def _format_my_agent(spec: PromptSpec) -> str:
    reqs = "\n".join(f"- {r}" for r in spec.requirements)
    checks = "\n".join(f"- {c}" for c in spec.acceptance_criteria)
    return f"## Goal\n{spec.intent}\n\n## Changes\n{reqs}\n\n## Verify\n{checks}"
```

Then wire `"my-agent": _format_my_agent` into the formatter dispatch map inside `format_prompt()`. Because `resolve_target()`, `list_targets()`, the CLI `targets` command, and the MCP `list_agent_targets` tool all read from `TARGETS`, the new agent is automatically available everywhere.

---

## Design Principles

- **Zero required dependencies**: Pure Python 3.11+ stdlib keeps installation instant, auditing trivial, and compatibility high across dev containers and CI environments.
- **Deterministic baseline**: The core compiler produces useful, repeatable specs offline with zero latency or token cost. LLM refinement is strictly opt-in.
- **Typed intermediate representation**: Separating `PromptSpec` extraction from target rendering avoids N×M prompt conversion logic and keeps every formatter concise and testable.
- **Strict safety by default**:
  - `dispatch_to_agent()` defaults to `execute=False` (dry-run).
  - Subprocess calls never use `shell=True`.
  - Missing repository paths and clipboard tools fail gracefully rather than crashing.
  - API keys are never printed, logged, or included in formatted prompts.
