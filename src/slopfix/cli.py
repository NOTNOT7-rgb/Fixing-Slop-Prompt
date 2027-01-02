"""Command-line interface for slopfix."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from slopfix.analyzer import analyze_prompt
from slopfix.formatters import format_prompt, list_targets, resolve_target
from slopfix.handoff import (
    build_handoff_command,
    copy_to_clipboard,
    dispatch_to_agent,
    write_prompt_file,
)
from slopfix.llm import list_available_providers, load_dotenv, refine_with_llm
from slopfix.mcp_server import run_stdio_server

try:
    from slopfix.schema import MAX_PROMPT_CHARS
except ImportError:
    MAX_PROMPT_CHARS = 16_000


def _read_prompt(raw_arg: str | None) -> str:
    """Return prompt text from CLI arg or stdin when omitted / '-'."""
    if raw_arg is None or raw_arg == "-":
        if sys.stdin is None:
            raise ValueError("No prompt provided and stdin is unavailable.")
        text = sys.stdin.read(MAX_PROMPT_CHARS + 1)
    else:
        text = raw_arg

    if len(text) > MAX_PROMPT_CHARS:
        raise ValueError(
            f"Prompt exceeds maximum length of {MAX_PROMPT_CHARS:,} characters."
        )

    text = text.strip()
    if not text:
        raise ValueError(
            "Prompt is empty. Pass a prompt argument or pipe text via stdin."
        )
    return text


def _format_spec_text(spec: Any) -> str:
    data = spec.to_dict()
    lines = [
        f"Intent: {data['intent']}",
        f"Summary: {data['summary']}",
        f"Task Type: {data['task_type']}",
        f"Risk Level: {data['risk_level']}",
    ]

    def _add_section(title: str, items: list[str]) -> None:
        if items:
            lines.append(f"\n{title}:")
            for item in items:
                lines.append(f"  - {item}")

    _add_section("Scope", data.get("scope", []))
    _add_section("Files Mentioned", data.get("files_mentioned", []))
    _add_section("Tech Stack", data.get("tech_stack", []))
    _add_section("Requirements", data.get("requirements", []))
    _add_section("Constraints", data.get("constraints", []))
    _add_section("Acceptance Criteria", data.get("acceptance_criteria", []))
    _add_section("Ambiguities", data.get("ambiguities", []))
    _add_section("Assumptions", data.get("assumptions", []))

    hints = data.get("context_hints", {})
    if hints:
        lines.append("\nContext Hints:")
        for key, value in hints.items():
            lines.append(f"  - {key}: {value}")

    return "\n".join(lines)


def _emit_mode_notice(*, used_llm: bool, provider_label: str | None = None) -> None:
    if used_llm:
        label = provider_label or "auto"
        print(f"[mode: LLM-refined via {label}]", file=sys.stderr)
    else:
        print(
            "[mode: offline deterministic template — pass --llm for AI rewrite]",
            file=sys.stderr,
        )


def _cmd_translate(args: argparse.Namespace) -> int:
    if not args.llm and (args.provider is not None or args.model is not None):
        raise ValueError("--provider and --model can only be used with --llm.")
    raw_prompt = _read_prompt(args.prompt)
    target = resolve_target(args.target)
    spec = analyze_prompt(raw_prompt, repo_path=args.repo)
    used_llm = False
    provider_label: str | None = None
    if args.llm:
        spec = refine_with_llm(spec, provider=args.provider, model=args.model)
        used_llm = True
        provider_label = spec.context_hints.get("llm_provider") or args.provider or "auto"

    translated = format_prompt(spec, target=target.name)
    handoff_cmd = build_handoff_command(translated)

    _emit_mode_notice(used_llm=used_llm, provider_label=provider_label)

    out_path: str | None = None
    if args.out:
        out_path = write_prompt_file(translated, args.out)
        if not args.json:
            print(f"Wrote translated prompt to {out_path}", file=sys.stderr)

    copied: bool | None = None
    if args.copy:
        copied = copy_to_clipboard(translated.prompt)
        if not args.json:
            status = "Copied prompt to clipboard." if copied else "Clipboard unavailable."
            print(status, file=sys.stderr)

    dispatch_result: dict[str, object] | None = None
    exit_code = 0
    if args.run:
        dispatch_result = dispatch_to_agent(translated, execute=True, cwd=args.repo)
        if not args.json:
            if dispatch_result.get("executed"):
                print(
                    f"Dispatched to {target.name} (command: {dispatch_result.get('command')}).",
                    file=sys.stderr,
                )
            else:
                err = dispatch_result.get("error") or dispatch_result.get("reason")
                print(f"Dispatch failed: {err}", file=sys.stderr)
        if dispatch_result.get("error") or (
            isinstance(dispatch_result.get("returncode"), int)
            and dispatch_result["returncode"] != 0
        ):
            exit_code = 1

    if args.json:
        payload = translated.to_dict()
        payload["handoff_command"] = handoff_cmd
        if out_path is not None:
            payload["out_path"] = out_path
        if copied is not None:
            payload["copied"] = copied
        if dispatch_result is not None:
            payload["dispatch"] = dispatch_result
        print(json.dumps(payload, indent=2))
    else:
        print(translated.prompt)

    return exit_code


def _cmd_analyze(args: argparse.Namespace) -> int:
    raw_prompt = _read_prompt(args.prompt)
    spec = analyze_prompt(raw_prompt, repo_path=args.repo)
    if args.json:
        print(json.dumps(spec.to_dict(), indent=2))
    else:
        print(_format_spec_text(spec))
    return 0


def _cmd_targets(args: argparse.Namespace) -> int:
    targets = list_targets()
    if args.json:
        print(json.dumps([t.to_dict() for t in targets], indent=2))
        return 0

    for t in targets:
        aliases = f" (aliases: {', '.join(t.aliases)})" if t.aliases else ""
        cli_hint = " ".join(t.cli_command) if t.cli_command else "copy/paste"
        print(f"{t.name}{aliases} - {t.display_name} [{cli_hint}]")
        print(f"  {t.description}")
        if t.best_for:
            print(f"  Best for: {t.best_for}")
    return 0


def _cmd_providers(args: argparse.Namespace) -> int:
    providers = list_available_providers()
    if args.json:
        print(json.dumps(providers, indent=2))
        return 0

    if providers:
        print("Available LLM refinement providers:")
        for provider in providers:
            print(f"  - {provider}")
    else:
        print("No LLM refinement providers configured.")
        print(
            "Set OPENAI_API_KEY, ANTHROPIC_API_KEY, or GEMINI_API_KEY to enable --llm."
        )
    return 0


def _cmd_mcp(_args: argparse.Namespace) -> int:
    run_stdio_server()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slopfix",
        description=(
            "Translate vague or messy coding prompts into structured technical "
            "specifications tailored for coding agents."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_translate = subparsers.add_parser(
        "translate",
        help="Translate a raw prompt into an agent-tailored specification.",
    )
    p_translate.add_argument(
        "prompt",
        nargs="?",
        default=None,
        help="Raw prompt text (omit or pass '-' to read from stdin).",
    )
    p_translate.add_argument(
        "-t",
        "--target",
        default="claude-code",
        help="Target coding agent name or alias (default: claude-code).",
    )
    p_translate.add_argument(
        "--repo",
        default=None,
        metavar="PATH",
        help="Optional repository path for context inspection.",
    )
    p_translate.add_argument(
        "--llm",
        action="store_true",
        help="Optionally refine the analyzed spec with an LLM provider.",
    )
    p_translate.add_argument(
        "--provider",
        default=None,
        metavar="NAME",
        help="LLM provider name for --llm (openai, anthropic, gemini).",
    )
    p_translate.add_argument(
        "--model",
        default=None,
        metavar="NAME",
        help="LLM model override for --llm.",
    )
    p_translate.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    p_translate.add_argument(
        "--out",
        default=None,
        metavar="FILE",
        help="Write the formatted prompt to FILE.",
    )
    p_translate.add_argument(
        "--copy",
        action="store_true",
        help="Best-effort copy the formatted prompt to the system clipboard.",
    )
    p_translate.add_argument(
        "--run",
        action="store_true",
        help="Dispatch the formatted prompt to the target agent CLI (opt-in).",
    )
    p_translate.set_defaults(func=_cmd_translate)

    p_analyze = subparsers.add_parser(
        "analyze",
        help="Analyze a raw prompt and output the intermediate PromptSpec.",
    )
    p_analyze.add_argument(
        "prompt",
        nargs="?",
        default=None,
        help="Raw prompt text (omit or pass '-' to read from stdin).",
    )
    p_analyze.add_argument(
        "--repo",
        default=None,
        metavar="PATH",
        help="Optional repository path for context inspection.",
    )
    p_analyze.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    p_analyze.set_defaults(func=_cmd_analyze)

    p_targets = subparsers.add_parser(
        "targets",
        help="List supported coding agent targets and aliases.",
    )
    p_targets.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    p_targets.set_defaults(func=_cmd_targets)

    p_providers = subparsers.add_parser(
        "providers",
        help="List configured optional LLM refinement providers.",
    )
    p_providers.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    p_providers.set_defaults(func=_cmd_providers)

    p_mcp = subparsers.add_parser(
        "mcp",
        help="Run the slopfix stdio JSON-RPC 2.0 MCP server.",
    )
    p_mcp.set_defaults(func=_cmd_mcp)

    return parser


def _print_welcome() -> int:
    print("Welcome to slopfix — turn messy prompts into clear coding-agent specs.")
    print("")
    print("Starter commands:")
    print('  slopfix translate "fix my login bug in src/auth.py" -t claude-code')
    print('  slopfix analyze "add dark mode toggle to settings"')
    print("")
    print("Run `slopfix --help` to see all commands and options.")
    return 0


def _run_interactive_translate() -> int:
    print("slopfix interactive mode (press Ctrl+C to cancel)")
    raw_prompt = input("1. What do you want to build or fix? ").strip()
    if not raw_prompt:
        raise ValueError("Prompt cannot be empty.")
    if len(raw_prompt) > MAX_PROMPT_CHARS:
        raise ValueError(
            f"Prompt exceeds maximum length of {MAX_PROMPT_CHARS:,} characters."
        )

    target_input = input("2. Which agent target? [claude-code]: ").strip()
    target_name = target_input or "claude-code"
    target = resolve_target(target_name)

    repo_input = input("3. Optional repo path (Enter to skip): ").strip()
    repo_path = repo_input or None

    spec = analyze_prompt(raw_prompt, repo_path=repo_path)
    translated = format_prompt(spec, target=target.name)
    _emit_mode_notice(used_llm=False)
    print("")
    print(translated.prompt)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``slopfix`` CLI."""
    load_dotenv()
    effective_argv = sys.argv[1:] if argv is None else list(argv)
    if not effective_argv:
        try:
            if sys.stdin is not None and sys.stdin.isatty():
                return _run_interactive_translate()
            return _print_welcome()
        except (EOFError, KeyboardInterrupt):
            print("", file=sys.stderr)
            return 130
        except (ValueError, RuntimeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    parser = build_parser()
    try:
        args = parser.parse_args(effective_argv)
        return int(args.func(args))
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
