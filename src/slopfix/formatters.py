"""Target registry and idiomatic prompt formatters for coding agents."""

from __future__ import annotations

import re
from typing import Callable
from xml.sax.saxutils import escape as xml_escape

from slopfix.schema import AgentTarget, PromptSpec, TranslatedPrompt

TARGETS: dict[str, AgentTarget] = {
    "claude-code": AgentTarget(
        name="claude-code",
        display_name="Claude Code",
        aliases=("claude", "cc"),
        description="Anthropic's agentic CLI optimized for XML-delimited engineering prompts.",
        output_format="xml",
        cli_command=["claude", "-p"],
        supports_stdin=True,
        best_for="Autonomous multi-file editing, debugging, and test loops with explicit XML tags.",
    ),
    "antigravity": AgentTarget(
        name="antigravity",
        display_name="Antigravity",
        aliases=("agy", "antigravity-ide"),
        description="Google Antigravity task brief with structured context, plan, guardrails, and verification.",
        output_format="markdown",
        cli_command=None,
        supports_stdin=False,
        best_for="Structured end-to-end engineering tasks requiring clear planning and verification criteria.",
    ),
    "codex": AgentTarget(
        name="codex",
        display_name="OpenAI Codex CLI",
        aliases=("openai-codex", "codex-cli"),
        description="OpenAI Codex CLI formatted as a crisp, imperative, test-driven execution spec.",
        output_format="markdown",
        cli_command=["codex", "exec"],
        supports_stdin=True,
        best_for="Direct, imperative, test-driven implementation runs in sandboxed CLI workflows.",
    ),
    "cursor": AgentTarget(
        name="cursor",
        display_name="Cursor",
        aliases=("cursor-agent",),
        description="Cursor workspace-anchored prompt with file references and minimal-diff guidance.",
        output_format="markdown",
        cli_command=None,
        supports_stdin=False,
        best_for="Interactive IDE agent sessions targeting specific files with tight diffs.",
    ),
    "windsurf": AgentTarget(
        name="windsurf",
        display_name="Windsurf (Cascade)",
        aliases=("cascade",),
        description="Windsurf Cascade prompt with explicit context, planned edits, and verification steps.",
        output_format="markdown",
        cli_command=None,
        supports_stdin=False,
        best_for="Multi-step Cascade editing flows across related files.",
    ),
    "aider": AgentTarget(
        name="aider",
        display_name="Aider",
        aliases=(),
        description="Concise, direct edit instruction tuned for Aider's file-focused workflow.",
        output_format="plain",
        cli_command=["aider", "--message"],
        supports_stdin=False,
        best_for="Focused, minimal-token edit instructions with explicit target files and test command.",
    ),
    "gemini-cli": AgentTarget(
        name="gemini-cli",
        display_name="Gemini CLI",
        aliases=("gemini",),
        description="Gemini CLI structured markdown prompt with clear sections and verification criteria.",
        output_format="markdown",
        cli_command=["gemini", "-p"],
        supports_stdin=True,
        best_for="Clean markdown specifications for command-line Gemini coding workflows.",
    ),
    "copilot": AgentTarget(
        name="copilot",
        display_name="GitHub Copilot",
        aliases=("github-copilot", "copilot-cli"),
        description="Compact, focused prompt for GitHub Copilot Chat or CLI suggestions.",
        output_format="markdown",
        cli_command=["gh", "copilot", "suggest"],
        supports_stdin=False,
        best_for="Concise single-task instructions for Copilot Chat or gh copilot.",
    ),
    "generic": AgentTarget(
        name="generic",
        display_name="Generic Markdown",
        aliases=("markdown", "md"),
        description="Universal technical specification markdown compatible with any coding agent.",
        output_format="markdown",
        cli_command=None,
        supports_stdin=False,
        best_for="Tool-agnostic specs for PR descriptions, issues, or pasting into any AI assistant.",
    ),
}

_ALIAS_INDEX: dict[str, str] = {}
for _canonical_name, _agent in TARGETS.items():
    _ALIAS_INDEX[_canonical_name.lower()] = _canonical_name
    for _alias in _agent.aliases:
        _ALIAS_INDEX[_alias.lower()] = _canonical_name


def resolve_target(name: str) -> AgentTarget:
    """Resolve a target name or alias (case-insensitive) to its AgentTarget.

    Raises:
        ValueError: If the target name or alias is not recognized.
    """
    normalized = (name or "").strip().lower()
    canonical = _ALIAS_INDEX.get(normalized)
    if canonical is None:
        valid = ", ".join(TARGETS.keys())
        raise ValueError(f"Unknown target {name!r}. Valid targets: {valid}")
    return TARGETS[canonical]


def list_targets() -> list[AgentTarget]:
    """Return all registered coding agent targets in registry order."""
    return list(TARGETS.values())


_FENCE_RE = re.compile(r"`{3,}")
_HORIZONTAL_RULE_RE = re.compile(r"^([-*_])\1{2,}\s*$")
_ATX_HEADING_RE = re.compile(r"(^|\s)(#{1,6})(\s)")


def _md_safe(text: str) -> str:
    """Neutralize Markdown heading/section spoofing and XML tag injection in user text."""
    collapsed = re.sub(r"[\r\n]+", " ", text).strip()
    if not collapsed:
        return ""
    safe = _FENCE_RE.sub("'''", collapsed)
    safe = safe.replace("<", "&lt;").replace(">", "&gt;")
    if _HORIZONTAL_RULE_RE.match(safe):
        safe = "\\" + safe
    elif safe.startswith("#"):
        safe = "\\" + safe
    safe = _ATX_HEADING_RE.sub(lambda m: f"{m.group(1)}\\{m.group(2)}{m.group(3)}", safe)
    return safe


def _bullets(items: list[str], fallback: str = "None specified.") -> str:
    cleaned = [_md_safe(item) for item in items if item and _md_safe(item)]
    if not cleaned:
        return f"- {_md_safe(fallback)}"
    return "\n".join(f"- {item}" for item in cleaned)


def _numbered(items: list[str], fallback: str = "None specified.") -> str:
    cleaned = [_md_safe(item) for item in items if item and _md_safe(item)]
    if not cleaned:
        return f"1. {_md_safe(fallback)}"
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(cleaned, start=1))


def _checklist(items: list[str], fallback: str = "Verify changes pass existing checks.") -> str:
    cleaned = [_md_safe(item) for item in items if item and _md_safe(item)]
    if not cleaned:
        return f"- [ ] {_md_safe(fallback)}"
    return "\n".join(f"- [ ] {item}" for item in cleaned)


def _context_lines(spec: PromptSpec) -> list[str]:
    lines: list[str] = [f"Task type: {spec.task_type}", f"Risk level: {spec.risk_level}"]
    if spec.tech_stack:
        lines.append(f"Tech stack: {', '.join(spec.tech_stack)}")
    if spec.files_mentioned:
        lines.append(f"Files mentioned: {', '.join(spec.files_mentioned)}")
    if spec.scope:
        scope_items = [item.strip().rstrip(".") for item in spec.scope if item and item.strip()]
        if scope_items:
            lines.append(f"Scope: {'; '.join(scope_items)}")
    for key, value in spec.context_hints.items():
        if value:
            lines.append(f"{key}: {value}")
    return lines


def _verification_command(spec: PromptSpec) -> str:
    for key in ("test_command", "test_runner", "verification"):
        val = spec.context_hints.get(key)
        if val and val.strip():
            return val.strip()
    return "Run the project's existing test suite and relevant checks."


def _build_plan_steps(spec: PromptSpec) -> list[str]:
    if spec.files_mentioned:
        files_label = ", ".join(spec.files_mentioned)
        inspect_step = f"Inspect the relevant code in {files_label} and surrounding modules."
    else:
        inspect_step = "Locate and inspect the relevant files in the repository."

    action_by_type = {
        "bugfix": "Reproduce the issue and isolate the root cause before making edits.",
        "feature": "Design the minimal implementation that fits existing repository conventions.",
        "refactor": "Outline the structural change while preserving current external behavior.",
        "test": "Identify missing test coverage and edge cases for the target behavior.",
        "docs": "Identify outdated or missing sections that need documentation updates.",
        "review": "Audit the target code for correctness, edge cases, and maintainability issues.",
        "infra": "Inspect current build, CI, or environment configuration and identify minimal changes.",
        "research": "Gather evidence from the codebase and summarize options with trade-offs.",
    }
    design_step = action_by_type.get(
        spec.task_type,
        "Plan the smallest clean change that satisfies all requirements.",
    )
    implement_step = (
        f"Implement the required changes ({len(spec.requirements)} explicit requirement(s))."
        if spec.requirements
        else "Implement the required changes with minimal, focused diffs."
    )
    verify_step = f"Verify: {_verification_command(spec)}"
    return [inspect_step, design_step, implement_step, verify_step]


def _xml_safe(text: str) -> str:
    """Escape XML special characters and collapse newlines/fences in user text."""
    collapsed = re.sub(r"[\r\n]+", " ", text).strip()
    collapsed = _FENCE_RE.sub("'''", collapsed)
    return xml_escape(collapsed)


def _format_claude_code(spec: PromptSpec) -> str:
    objective_body = spec.summary or spec.intent
    context_items = _context_lines(spec)
    context_xml = "\n".join(f"  - {_xml_safe(line)}" for line in context_items)

    req_items = spec.requirements or [spec.intent]
    req_xml = "\n".join(f"  - {_xml_safe(item)}" for item in req_items)

    constraint_items = spec.constraints or [
        "Keep changes minimal and aligned with existing repository conventions.",
        "Do not introduce unnecessary dependencies or unrelated refactors.",
    ]
    constraints_xml = "\n".join(f"  - {_xml_safe(item)}" for item in constraint_items)

    verify_items = spec.acceptance_criteria or [_verification_command(spec)]
    verify_xml = "\n".join(f"  - {_xml_safe(item)}" for item in verify_items)

    open_items: list[str] = []
    for item in spec.ambiguities:
        open_items.append(f"Clarify: {item}")
    for item in spec.assumptions:
        open_items.append(f"Assumption: {item}")
    if not open_items:
        open_items.append("None identified.")
    open_xml = "\n".join(f"  - {_xml_safe(item)}" for item in open_items)

    return "\n".join(
        [
            "<objective>",
            f"  {_xml_safe(objective_body)}",
            "</objective>",
            "",
            "<context>",
            context_xml,
            "</context>",
            "",
            "<requirements>",
            req_xml,
            "</requirements>",
            "",
            "<constraints>",
            constraints_xml,
            "</constraints>",
            "",
            "<verification>",
            verify_xml,
            "</verification>",
            "",
            "<open_questions>",
            open_xml,
            "</open_questions>",
        ]
    )


def _format_antigravity(spec: PromptSpec) -> str:
    objective = _md_safe(spec.summary or spec.intent)
    context_block = _bullets(_context_lines(spec))
    plan_block = _numbered(_build_plan_steps(spec))
    req_block = _bullets(spec.requirements or [spec.intent])
    constraints_block = _bullets(
        spec.constraints,
        fallback="Keep changes minimal, scoped, and consistent with existing codebase patterns.",
    )
    verify_block = _checklist(
        spec.acceptance_criteria,
        fallback=_verification_command(spec),
    )

    open_and_assumptions: list[str] = []
    for q in spec.ambiguities:
        open_and_assumptions.append(f"**Question:** {q}")
    for a in spec.assumptions:
        open_and_assumptions.append(f"**Assumption:** {a}")
    open_block = _bullets(open_and_assumptions, fallback="No open questions or extra assumptions.")

    return "\n".join(
        [
            f"# Task Brief: {_md_safe(spec.task_type.title())}",
            "",
            "## Objective",
            objective,
            "",
            "## Repository Context",
            context_block,
            "",
            "## Step-by-Step Plan",
            plan_block,
            "",
            "## Requirements",
            req_block,
            "",
            "## Constraints & Guardrails",
            constraints_block,
            "",
            "## Verification & Acceptance Criteria",
            verify_block,
            "",
            "## Open Questions / Assumptions",
            open_block,
        ]
    )


def _format_codex(spec: PromptSpec) -> str:
    sections: list[str] = [
        f"TASK ({_md_safe(spec.task_type.upper())} | risk={_md_safe(spec.risk_level)}):",
        _md_safe(spec.summary or spec.intent),
        "",
    ]

    if spec.files_mentioned:
        sections.extend(["FILES:", ", ".join(_md_safe(f) for f in spec.files_mentioned), ""])

    if spec.tech_stack:
        sections.extend(["TECH STACK:", ", ".join(_md_safe(t) for t in spec.tech_stack), ""])

    if spec.context_hints:
        sections.append("CONTEXT:")
        sections.extend(
            f"- {_md_safe(k)}: {_md_safe(v)}" for k, v in spec.context_hints.items() if v
        )
        sections.append("")

    sections.extend(
        [
            "REQUIREMENTS:",
            _numbered(spec.requirements or [spec.intent]),
            "",
            "CONSTRAINTS:",
            _bullets(
                spec.constraints,
                fallback="Make the smallest correct change. Do not touch unrelated files.",
            ),
            "",
            "ACCEPTANCE CRITERIA:",
            _bullets(spec.acceptance_criteria, fallback=_verification_command(spec)),
            "",
            "EXECUTION PROTOCOL:",
            "1. Inspect the relevant code and tests before editing.",
            "2. Apply minimal, idiomatic edits that meet every requirement above.",
            f"3. Run verification: {_md_safe(_verification_command(spec))}",
            "4. Summarize changed files and exact verification results.",
        ]
    )

    if spec.ambiguities:
        sections.extend(["", "AMBIGUITIES TO NOTE:", _bullets(spec.ambiguities)])

    if spec.assumptions:
        sections.extend(["", "ASSUMPTIONS:", _bullets(spec.assumptions)])

    return "\n".join(sections)


def _format_cursor(spec: PromptSpec) -> str:
    file_refs = (
        " ".join(f"@{_md_safe(f)}" for f in spec.files_mentioned)
        if spec.files_mentioned
        else "Workspace files (locate relevant modules first)"
    )
    sections = [
        f"## Goal ({_md_safe(spec.task_type)} — {_md_safe(spec.risk_level)} risk)",
        _md_safe(spec.summary or spec.intent),
        "",
        "## Workspace References",
        f"- Files: {file_refs}",
    ]
    if spec.tech_stack:
        sections.append(f"- Stack: {', '.join(_md_safe(t) for t in spec.tech_stack)}")
    for k, v in spec.context_hints.items():
        if v:
            sections.append(f"- {_md_safe(k)}: {_md_safe(v)}")

    sections.extend(
        [
            "",
            "## Requested Changes",
            _bullets(spec.requirements or [spec.intent]),
            "",
            "## Diff & Style Guidelines",
            _bullets(
                spec.constraints
                + ["Prefer minimal, reviewable diffs; avoid unrelated formatting or refactors."]
            ),
            "",
            "## Verification Checklist",
            _checklist(spec.acceptance_criteria, fallback=_verification_command(spec)),
        ]
    )

    if spec.ambiguities or spec.assumptions:
        notes = [f"Question: {q}" for q in spec.ambiguities] + [
            f"Assumption: {a}" for a in spec.assumptions
        ]
        sections.extend(["", "## Clarifications & Assumptions", _bullets(notes)])

    return "\n".join(sections)


def _format_windsurf(spec: PromptSpec) -> str:
    sections = [
        f"## Cascade Task: {_md_safe(spec.summary or spec.intent)}",
        "",
        "### Context",
        _bullets(_context_lines(spec)),
        "",
        "### Planned Edits",
        _numbered(_build_plan_steps(spec)),
        "",
        "### Explicit Requirements",
        _bullets(spec.requirements or [spec.intent]),
        "",
        "### Guardrails",
        _bullets(
            spec.constraints,
            fallback="Preserve existing public interfaces and keep edits tightly scoped.",
        ),
        "",
        "### Verification Steps",
        _checklist(spec.acceptance_criteria, fallback=_verification_command(spec)),
    ]

    if spec.ambiguities or spec.assumptions:
        items = [f"Open question: {q}" for q in spec.ambiguities] + [
            f"Assumption: {a}" for a in spec.assumptions
        ]
        sections.extend(["", "### Notes & Open Questions", _bullets(items)])

    return "\n".join(sections)


def _format_aider(spec: PromptSpec) -> str:
    files = (
        ", ".join(_md_safe(f) for f in spec.files_mentioned)
        if spec.files_mentioned
        else "(identify target files)"
    )
    lines = [
        f"Goal: {_md_safe(spec.summary or spec.intent)}",
        f"Type: {_md_safe(spec.task_type)} | Risk: {_md_safe(spec.risk_level)}",
        f"Target files: {files}",
        "",
        "Required changes:",
        _bullets(spec.requirements or [spec.intent]),
    ]
    if spec.constraints:
        lines.extend(["", "Constraints:", _bullets(spec.constraints)])
    lines.extend(["", f"Verify with: {_md_safe(_verification_command(spec))}"])
    if spec.acceptance_criteria:
        lines.extend(["", "Done when:", _bullets(spec.acceptance_criteria)])
    if spec.ambiguities:
        lines.extend(["", "Ask before guessing if:", _bullets(spec.ambiguities)])
    return "\n".join(lines)


def _format_gemini_cli(spec: PromptSpec) -> str:
    title = _md_safe(spec.summary or spec.intent)
    sections = [
        f"# {title}",
        "",
        "## Context",
        _bullets(_context_lines(spec)),
        "",
        "## Scope",
        _bullets(
            spec.scope,
            fallback=f"Limit changes to the {_md_safe(spec.task_type)} task described above.",
        ),
        "",
        "## Requirements",
        _bullets(spec.requirements or [spec.intent]),
        "",
        "## Constraints",
        _bullets(
            spec.constraints,
            fallback="Keep modifications minimal and follow existing repository conventions.",
        ),
        "",
        "## Verification Criteria",
        _checklist(spec.acceptance_criteria, fallback=_verification_command(spec)),
    ]
    if spec.assumptions or spec.ambiguities:
        sections.extend(["", "## Assumptions & Open Questions"])
        combined = [f"Question: {q}" for q in spec.ambiguities] + [
            f"Assumption: {a}" for a in spec.assumptions
        ]
        sections.append(_bullets(combined))
    return "\n".join(sections)


def _format_copilot(spec: PromptSpec) -> str:
    context_parts = [f"type={_md_safe(spec.task_type)}", f"risk={_md_safe(spec.risk_level)}"]
    if spec.tech_stack:
        context_parts.append(f"stack={', '.join(_md_safe(t) for t in spec.tech_stack)}")
    if spec.files_mentioned:
        context_parts.append(f"files={', '.join(_md_safe(f) for f in spec.files_mentioned)}")
    if spec.context_hints.get("repo_name"):
        context_parts.append(f"repo={_md_safe(spec.context_hints['repo_name'])}")

    lines = [
        f"**Context:** {'; '.join(context_parts)}",
        f"**Task:** {_md_safe(spec.summary or spec.intent)}",
    ]
    if spec.requirements:
        lines.extend(["", "**Requirements:**", _bullets(spec.requirements)])
    lines.extend(
        [
            "",
            "**Constraints:**",
            _bullets(spec.constraints, fallback="Minimal diff; follow existing repo style."),
            "",
            "**Checks:**",
            _bullets(spec.acceptance_criteria, fallback=_verification_command(spec)),
        ]
    )
    if spec.ambiguities:
        lines.extend(["", "**Open Questions:**", _bullets(spec.ambiguities)])
    return "\n".join(lines)


def _format_generic(spec: PromptSpec) -> str:
    stack = ", ".join(_md_safe(t) for t in spec.tech_stack) if spec.tech_stack else "Not specified"
    files = (
        ", ".join(_md_safe(f) for f in spec.files_mentioned)
        if spec.files_mentioned
        else "Not specified"
    )
    summary = _md_safe(spec.summary or spec.intent)

    sections = [
        f"# Specification: {summary}",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Task Type | `{_md_safe(spec.task_type)}` |",
        f"| Risk Level | `{_md_safe(spec.risk_level)}` |",
        f"| Tech Stack | {stack} |",
        f"| Files Mentioned | {files} |",
        "",
        "## Summary",
        summary,
        "",
        "## Scope",
        _bullets(spec.scope, fallback="To be confirmed during codebase inspection."),
        "",
        "## Requirements",
        _bullets(spec.requirements or [spec.intent]),
        "",
        "## Constraints",
        _bullets(
            spec.constraints,
            fallback="Preserve existing behavior outside the requested scope.",
        ),
        "",
        "## Acceptance Criteria",
        _checklist(spec.acceptance_criteria, fallback=_verification_command(spec)),
    ]

    if spec.context_hints:
        sections.extend(
            [
                "",
                "## Repository & Environment Context",
                _bullets([f"{k}: {v}" for k, v in spec.context_hints.items() if v]),
            ]
        )

    if spec.assumptions:
        sections.extend(["", "## Assumptions", _bullets(spec.assumptions)])

    if spec.ambiguities:
        sections.extend(["", "## Open Questions / Ambiguities", _bullets(spec.ambiguities)])

    return "\n".join(sections)


_FORMATTERS: dict[str, Callable[[PromptSpec], str]] = {
    "claude-code": _format_claude_code,
    "antigravity": _format_antigravity,
    "codex": _format_codex,
    "cursor": _format_cursor,
    "windsurf": _format_windsurf,
    "aider": _format_aider,
    "gemini-cli": _format_gemini_cli,
    "copilot": _format_copilot,
    "generic": _format_generic,
}


def format_prompt(spec: PromptSpec, target: str = "generic") -> TranslatedPrompt:
    """Format a PromptSpec into an idiomatic prompt for the specified coding agent.

    Args:
        spec: Structured prompt specification produced by the analyzer or LLM refiner.
        target: Canonical target name or alias (case-insensitive). Defaults to "generic".

    Returns:
        TranslatedPrompt containing the formatted prompt text and target metadata.
    """
    agent = resolve_target(target)
    formatter = _FORMATTERS[agent.name]
    rendered = formatter(spec)
    metadata: dict[str, str] = {
        "display_name": agent.display_name,
        "output_format": agent.output_format,
        "task_type": spec.task_type,
        "risk_level": spec.risk_level,
        "requested_target": target,
        "has_cli_command": "true" if agent.cli_command else "false",
    }
    return TranslatedPrompt(
        target=agent.name,
        spec=spec,
        prompt=rendered,
        metadata=metadata,
    )
