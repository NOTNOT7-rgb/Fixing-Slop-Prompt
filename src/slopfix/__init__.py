"""slopfix: translate vague slop prompts into agent-ready technical specs."""

from slopfix.analyzer import analyze_prompt, inspect_repo
from slopfix.llm import list_available_providers, load_dotenv, refine_with_llm
from slopfix.schema import MAX_PROMPT_CHARS, AgentTarget, PromptSpec, TranslatedPrompt

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "MAX_PROMPT_CHARS",
    "AgentTarget",
    "PromptSpec",
    "TranslatedPrompt",
    "analyze_prompt",
    "inspect_repo",
    "list_available_providers",
    "load_dotenv",
    "refine_with_llm",
]
