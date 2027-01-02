"""Lightweight pure-stdlib stdio JSON-RPC 2.0 MCP server for slopfix."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, TextIO

from slopfix.analyzer import analyze_prompt
from slopfix.formatters import format_prompt, list_targets
from slopfix.schema import MAX_PROMPT_CHARS

PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS = frozenset({"2025-03-26", "2024-11-05"})
SERVER_INFO = {"name": "slopfix", "version": "0.1.0"}
SERVER_CAPABILITIES: dict[str, Any] = {"tools": {}}

JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL_ERROR = -32603

MAX_MCP_LINE_BYTES = 1_048_576

TOOLS: list[dict[str, Any]] = [
    {
        "name": "translate_slop_prompt",
        "description": (
            "Translate a messy or vague coding prompt into a structured, "
            "high-signal technical specification tailored for a coding agent."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "raw_prompt": {
                    "type": "string",
                    "description": "The raw, informal, or underspecified user prompt.",
                },
                "target": {
                    "type": "string",
                    "description": (
                        "Target coding agent (e.g. claude-code, antigravity, codex, "
                        "cursor, windsurf, aider, gemini-cli, copilot, generic)."
                    ),
                    "default": "claude-code",
                },
                "repo_path": {
                    "type": ["string", "null"],
                    "description": "Optional path to a repository for context inspection.",
                },
            },
            "required": ["raw_prompt"],
        },
    },
    {
        "name": "analyze_slop_prompt",
        "description": (
            "Analyze a raw prompt and return the structured PromptSpec JSON "
            "(intent, task type, requirements, constraints, acceptance criteria, "
            "ambiguities, assumptions, and optional repository context)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "raw_prompt": {
                    "type": "string",
                    "description": "The raw, informal, or underspecified user prompt.",
                },
                "repo_path": {
                    "type": ["string", "null"],
                    "description": "Optional path to a repository for context inspection.",
                },
            },
            "required": ["raw_prompt"],
        },
    },
    {
        "name": "list_agent_targets",
        "description": "List all supported coding agent targets and their aliases.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(
    req_id: Any, code: int, message: str, data: Any | None = None
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _text_content(text: str, *, is_error: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        payload["isError"] = True
    return payload


def _get_allowed_repo_roots() -> list[Path]:
    raw = os.environ.get("SLOPFIX_ALLOWED_REPOS", "").strip()
    if raw:
        roots = [
            Path(entry).expanduser().resolve()
            for entry in raw.split(os.pathsep)
            if entry.strip()
        ]
        if roots:
            return roots
    return [Path.cwd().resolve()]


def _validate_repo_path(repo_path: Any) -> tuple[str | None, str | None]:
    if repo_path is None:
        return None, None
    if not isinstance(repo_path, str):
        return None, "Parameter 'repo_path' must be a string or null."
    if not repo_path.strip():
        return None, None

    target = Path(repo_path).expanduser().resolve()
    allowed_roots = _get_allowed_repo_roots()
    if any(target.is_relative_to(root) for root in allowed_roots):
        return str(target), None

    roots_str = os.pathsep.join(str(r) for r in allowed_roots)
    return (
        None,
        f"Access denied for repo_path '{repo_path}'. It is outside the allowed "
        f"roots ({roots_str}). Set SLOPFIX_ALLOWED_REPOS to allow additional "
        "repository directories.",
    )


def _prompt_length_error(raw_prompt: str) -> str | None:
    if len(raw_prompt) > MAX_PROMPT_CHARS:
        return (
            f"Parameter 'raw_prompt' exceeds maximum length of "
            f"{MAX_PROMPT_CHARS:,} characters."
        )
    return None


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "translate_slop_prompt":
        raw_prompt = arguments.get("raw_prompt")
        if not isinstance(raw_prompt, str) or not raw_prompt.strip():
            return _text_content(
                "Parameter 'raw_prompt' must be a non-empty string.", is_error=True
            )
        length_error = _prompt_length_error(raw_prompt)
        if length_error is not None:
            return _text_content(length_error, is_error=True)
        target = arguments.get("target", "claude-code")
        if target is None:
            target = "claude-code"
        if not isinstance(target, str):
            return _text_content(
                "Parameter 'target' must be a string.", is_error=True
            )
        repo_path, repo_err = _validate_repo_path(arguments.get("repo_path"))
        if repo_err is not None:
            return _text_content(repo_err, is_error=True)
        spec = analyze_prompt(raw_prompt, repo_path=repo_path)
        translated = format_prompt(spec, target=target)
        return _text_content(translated.prompt)

    if name == "analyze_slop_prompt":
        raw_prompt = arguments.get("raw_prompt")
        if not isinstance(raw_prompt, str) or not raw_prompt.strip():
            return _text_content(
                "Parameter 'raw_prompt' must be a non-empty string.", is_error=True
            )
        length_error = _prompt_length_error(raw_prompt)
        if length_error is not None:
            return _text_content(length_error, is_error=True)
        repo_path, repo_err = _validate_repo_path(arguments.get("repo_path"))
        if repo_err is not None:
            return _text_content(repo_err, is_error=True)
        spec = analyze_prompt(raw_prompt, repo_path=repo_path)
        return _text_content(json.dumps(spec.to_dict(), indent=2))

    if name == "list_agent_targets":
        targets = [target.to_dict() for target in list_targets()]
        return _text_content(json.dumps(targets, indent=2))

    raise KeyError(name)


def handle_request(request: Any) -> dict[str, Any] | None:
    """Process a single parsed JSON-RPC 2.0 request dict.

    Returns a JSON-RPC response dict, or ``None`` for notifications.
    """
    if not isinstance(request, dict):
        return _jsonrpc_error(None, JSONRPC_INVALID_REQUEST, "Invalid Request")

    req_id = request.get("id")
    is_notification = "id" not in request

    if request.get("jsonrpc") != "2.0":
        return _jsonrpc_error(
            req_id, JSONRPC_INVALID_REQUEST, "Invalid Request: expected jsonrpc '2.0'"
        )

    method = request.get("method")
    if not isinstance(method, str) or not method:
        return _jsonrpc_error(
            req_id, JSONRPC_INVALID_REQUEST, "Invalid Request: missing method"
        )

    params = request.get("params")
    if params is None:
        params = {}
    elif not isinstance(params, dict):
        return _jsonrpc_error(
            req_id, JSONRPC_INVALID_PARAMS, "Invalid params: expected object"
        )

    # Notifications require no response.
    if method == "notifications/initialized" or (
        is_notification and method.startswith("notifications/")
    ):
        return None

    if is_notification:
        return None

    if method == "initialize":
        requested_version = params.get("protocolVersion")
        negotiated_version = (
            requested_version
            if isinstance(requested_version, str)
            and requested_version in SUPPORTED_PROTOCOL_VERSIONS
            else PROTOCOL_VERSION
        )
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": negotiated_version,
                "capabilities": SERVER_CAPABILITIES,
                "serverInfo": SERVER_INFO,
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(
                req_id, JSONRPC_INVALID_PARAMS, "Invalid params: missing tool name"
            )
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        elif not isinstance(arguments, dict):
            return _jsonrpc_error(
                req_id,
                JSONRPC_INVALID_PARAMS,
                "Invalid params: tool arguments must be an object",
            )
        try:
            result = _call_tool(tool_name, arguments)
            return _jsonrpc_result(req_id, result)
        except KeyError:
            return _jsonrpc_error(
                req_id, JSONRPC_INVALID_PARAMS, f"Unknown tool: {tool_name}"
            )
        except ValueError as exc:
            return _jsonrpc_result(req_id, _text_content(str(exc), is_error=True))
        except Exception as exc:
            return _jsonrpc_error(
                req_id, JSONRPC_INTERNAL_ERROR, f"Tool execution failed: {exc}"
            )

    return _jsonrpc_error(
        req_id, JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}"
    )


def handle_message(raw_line: str) -> dict[str, Any] | None:
    """Parse and handle a single line-delimited JSON-RPC 2.0 message."""
    try:
        payload = json.loads(raw_line)
    except json.JSONDecodeError as exc:
        return _jsonrpc_error(None, JSONRPC_PARSE_ERROR, f"Parse error: {exc.msg}")
    return handle_request(payload)


def _silence_stdout_on_disconnect(out_stream: TextIO) -> None:
    """Stop interpreter shutdown from flushing to a closed stdout pipe."""
    try:
        if out_stream is sys.stdout:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
    except OSError:
        pass
    try:
        if out_stream is getattr(sys, "__stdout__", None):
            devnull_fd = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(devnull_fd, 1)
            finally:
                os.close(devnull_fd)
    except OSError:
        pass


def _drain_line(in_stream: TextIO, chunk_size: int = 65_536) -> None:
    """Discard the remainder of an oversized line without buffering it."""
    while True:
        chunk = in_stream.readline(chunk_size)
        if not chunk or chunk.endswith("\n"):
            return


def _write_response(out_stream: TextIO, response: dict[str, Any]) -> bool:
    """Write a JSON-RPC response line; return False on disconnect."""
    try:
        out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
        out_stream.flush()
        return True
    except (BrokenPipeError, OSError):
        _silence_stdout_on_disconnect(out_stream)
        return False


def run_stdio_server(
    stdin: TextIO | None = None, stdout: TextIO | None = None
) -> None:
    """Run the MCP server reading line-delimited JSON-RPC from stdin."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout

    while True:
        line = in_stream.readline(MAX_MCP_LINE_BYTES + 1)
        if not line:
            break
        if len(line) > MAX_MCP_LINE_BYTES or (
            len(line) == MAX_MCP_LINE_BYTES and not line.endswith("\n")
        ):
            if not line.endswith("\n"):
                _drain_line(in_stream)
            error_response = _jsonrpc_error(
                None,
                JSONRPC_INVALID_REQUEST,
                f"Request line exceeds maximum size of {MAX_MCP_LINE_BYTES} bytes.",
            )
            if not _write_response(out_stream, error_response):
                break
            continue

        stripped = line.strip()
        if not stripped:
            continue
        try:
            response = handle_message(stripped)
        except Exception:
            response = _jsonrpc_error(
                None, JSONRPC_INTERNAL_ERROR, "Internal server error"
            )
        if response is None:
            continue
        if not _write_response(out_stream, response):
            break
