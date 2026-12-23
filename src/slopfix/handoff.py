"""Safe handoff helpers for writing, copying, and dispatching translated prompts."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

from slopfix.formatters import resolve_target
from slopfix.schema import TranslatedPrompt

_CLIPBOARD_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("pbcopy",),
    ("wl-copy",),
    ("xclip", "-selection", "clipboard"),
    ("xsel", "--clipboard", "--input"),
)


def build_handoff_command(translated: TranslatedPrompt) -> list[str] | None:
    """Build a safe argv list for launching the target agent CLI, or None if unsupported."""
    agent = resolve_target(translated.target)
    if not agent.cli_command:
        return None
    cmd = list(agent.cli_command)
    if agent.supports_stdin:
        return cmd
    if cmd[-1].startswith("-"):
        return [*cmd, translated.prompt]
    if translated.prompt.startswith("-"):
        return [*cmd, "--", translated.prompt]
    return [*cmd, translated.prompt]


def write_prompt_file(translated: TranslatedPrompt, path: str) -> str:
    """Write the translated prompt as UTF-8 text, creating parent directories if needed.

    Returns the resolved filesystem path string.
    """
    target_path = Path(path).expanduser().resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(translated.prompt, encoding="utf-8")
    return str(target_path)


def copy_to_clipboard(text: str) -> bool:
    """Best-effort clipboard copy via platform CLI tools without shell=True.

    Returns True if a clipboard utility succeeded, or False if none is available.
    """
    for cmd in _CLIPBOARD_COMMANDS:
        if shutil.which(cmd[0]) is None:
            continue
        try:
            result = subprocess.run(
                list(cmd),
                input=text,
                text=True,
                capture_output=True,
                check=False,
                timeout=5,
            )
            if result.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def dispatch_to_agent(
    translated: TranslatedPrompt,
    execute: bool = False,
    cwd: str | None = None,
    timeout: int = 120,
) -> dict[str, object]:
    """Safely prepare or execute a coding-agent CLI handoff command.

    Defaults to dry-run mode (execute=False). Never invokes a shell.
    """
    agent = resolve_target(translated.target)
    command = build_handoff_command(translated)
    if not execute:
        return {
            "executed": False,
            "target": translated.target,
            "command": command,
            "uses_stdin": agent.supports_stdin,
            "reason": "dry_run",
            "prompt_length": len(translated.prompt),
        }

    if not command:
        return {
            "executed": False,
            "target": translated.target,
            "command": None,
            "uses_stdin": agent.supports_stdin,
            "error": f"Target '{translated.target}' does not define a CLI command",
        }

    binary = command[0]
    if shutil.which(binary) is None:
        return {
            "executed": False,
            "target": translated.target,
            "command": command,
            "uses_stdin": agent.supports_stdin,
            "error": f"Binary '{binary}' not found on PATH",
        }

    try:
        result = subprocess.run(
            command,
            input=translated.prompt if agent.supports_stdin else None,
            cwd=cwd,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "executed": False,
            "target": translated.target,
            "command": command,
            "uses_stdin": agent.supports_stdin,
            "error": f"Agent command timed out after {timeout}s",
        }
    except OSError as exc:
        return {
            "executed": False,
            "target": translated.target,
            "command": command,
            "uses_stdin": agent.supports_stdin,
            "error": str(exc),
        }

    return {
        "executed": True,
        "target": translated.target,
        "command": command,
        "uses_stdin": agent.supports_stdin,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
