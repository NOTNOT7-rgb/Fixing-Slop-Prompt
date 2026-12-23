"""Data models for slopfix prompt specifications and agent translations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_PROMPT_CHARS = 16_000


@dataclass
class PromptSpec:
    """Structured technical specification compiled from a raw prompt."""

    raw_prompt: str
    intent: str
    summary: str
    task_type: str
    scope: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    ambiguities: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    context_hints: dict[str, str] = field(default_factory=dict)
    files_mentioned: list[str] = field(default_factory=list)
    tech_stack: list[str] = field(default_factory=list)
    risk_level: str = "medium"

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "raw_prompt": self.raw_prompt,
            "intent": self.intent,
            "summary": self.summary,
            "task_type": self.task_type,
            "scope": list(self.scope),
            "requirements": list(self.requirements),
            "constraints": list(self.constraints),
            "acceptance_criteria": list(self.acceptance_criteria),
            "ambiguities": list(self.ambiguities),
            "assumptions": list(self.assumptions),
            "context_hints": dict(self.context_hints),
            "files_mentioned": list(self.files_mentioned),
            "tech_stack": list(self.tech_stack),
            "risk_level": self.risk_level,
        }


@dataclass(frozen=True)
class AgentTarget:
    """Metadata describing a coding agent prompt target."""

    name: str
    display_name: str
    aliases: tuple[str, ...]
    description: str
    output_format: str
    cli_command: list[str] | None
    supports_stdin: bool
    best_for: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "name": self.name,
            "display_name": self.display_name,
            "aliases": list(self.aliases),
            "description": self.description,
            "output_format": self.output_format,
            "cli_command": list(self.cli_command) if self.cli_command is not None else None,
            "supports_stdin": self.supports_stdin,
            "best_for": self.best_for,
        }


@dataclass
class TranslatedPrompt:
    """Final prompt rendered for a specific coding agent target."""

    target: str
    spec: PromptSpec
    prompt: str
    metadata: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "target": self.target,
            "spec": self.spec.to_dict(),
            "prompt": self.prompt,
            "metadata": dict(self.metadata),
        }
