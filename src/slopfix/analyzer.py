"""Deterministic slop-to-spec analyzer and optional repository inspector."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import tomllib

from slopfix.schema import PromptSpec

VALID_TASK_TYPES = (
    "feature",
    "bugfix",
    "refactor",
    "test",
    "docs",
    "review",
    "infra",
    "research",
)

# Multi-word filler/slop phrases removed before clause parsing (order: longest first).
_SLOP_PHRASES: tuple[str, ...] = (
    "just make it work",
    "make it just work",
    "make sure it doesnt break",
    "make sure it doesn't break",
    "can you please",
    "could you please",
    "would you please",
    "please help me",
    "help me to",
    "help me",
    "i need you to",
    "i want you to",
    "i would like you to",
    "if you can",
    "when you get a chance",
    "real quick",
    "super quick",
    "right now",
    "for me",
    "you know",
    "i guess",
    "i think",
    "kind of",
    "sort of",
    "or something",
    "or whatever",
    "and stuff",
    "and things",
    "all that stuff",
    "at all costs",
    "no cap",
    "for real",
)

_SLOP_SINGLE_WORDS: tuple[str, ...] = (
    "bro",
    "bruh",
    "dude",
    "fam",
    "bestie",
    "homie",
    "yo",
    "hey",
    "hi",
    "hello",
    "plz",
    "pls",
    "please",
    "thx",
    "thanks",
    "ty",
    "kinda",
    "sorta",
    "somehow",
    "literally",
    "basically",
    "honestly",
    "actually",
    "totally",
    "seriously",
    "definitely",
    "probably",
    "maybe",
    "hopefully",
    "lowkey",
    "highkey",
    "tbh",
    "ngl",
    "idk",
    "imo",
    "imho",
    "asap",
    "fr",
    "whatevs",
    "whatever",
    "gimme",
    "just",
    "really",
    "super",
    "very",
)

_TASK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "bugfix": (
        "bug",
        "fix",
        "broken",
        "crash",
        "crashes",
        "crashing",
        "error",
        "exception",
        "traceback",
        "fail",
        "fails",
        "failing",
        "failure",
        "regression",
        "issue",
        "hang",
        "hangs",
        "freeze",
        "leak",
        "timeout",
        "500",
        "404",
        "null",
        "undefined",
        "nan",
        "doesn't work",
        "doesnt work",
        "not working",
    ),
    "test": (
        "test",
        "tests",
        "testing",
        "unit test",
        "integration test",
        "e2e",
        "coverage",
        "pytest",
        "unittest",
        "jest",
        "vitest",
        "spec",
        "mock",
        "fixture",
    ),
    "refactor": (
        "refactor",
        "cleanup",
        "clean up",
        "restructure",
        "reorganize",
        "simplify",
        "extract",
        "modularize",
        "decouple",
        "rename",
        "dedupe",
        "deduplicate",
        "tidy",
        "messy",
        "spaghetti",
    ),
    "docs": (
        "doc",
        "docs",
        "documentation",
        "readme",
        "docstring",
        "comment",
        "comments",
        "guide",
        "tutorial",
        "changelog",
        "openapi",
        "swagger",
    ),
    "review": (
        "review",
        "audit",
        "check",
        "inspect",
        "critique",
        "security review",
        "code review",
        "find bugs",
        "look over",
        "spot issues",
    ),
    "infra": (
        "deploy",
        "deployment",
        "docker",
        "dockerfile",
        "kubernetes",
        "k8s",
        "ci",
        "cd",
        "ci/cd",
        "pipeline",
        "github actions",
        "workflow",
        "terraform",
        "helm",
        "nginx",
        "infra",
        "infrastructure",
        "build script",
        "env",
    ),
    "research": (
        "explain",
        "understand",
        "investigate",
        "explore",
        "compare",
        "evaluate",
        "benchmark",
        "profile",
        "why does",
        "how does",
        "figure out why",
        "research",
    ),
    "feature": (
        "add",
        "build",
        "create",
        "implement",
        "support",
        "introduce",
        "new",
        "feature",
        "endpoint",
        "page",
        "component",
        "button",
        "modal",
        "form",
        "api",
        "cli",
        "flag",
        "option",
        "mode",
        "webhook",
        "export",
        "import",
        "search",
        "filter",
    ),
}

_TECH_PATTERNS: tuple[tuple[str, str], ...] = (
    ("python", "Python"),
    ("pytest", "pytest"),
    ("fastapi", "FastAPI"),
    ("flask", "Flask"),
    ("django", "Django"),
    ("typescript", "TypeScript"),
    ("javascript", "JavaScript"),
    ("node.js", "Node.js"),
    ("nodejs", "Node.js"),
    ("next.js", "Next.js"),
    ("nextjs", "Next.js"),
    ("react", "React"),
    ("vue", "Vue"),
    ("svelte", "Svelte"),
    ("angular", "Angular"),
    ("express", "Express"),
    ("tailwind", "Tailwind CSS"),
    ("rust", "Rust"),
    ("cargo", "Cargo"),
    ("golang", "Go"),
    ("java", "Java"),
    ("kotlin", "Kotlin"),
    ("swift", "Swift"),
    ("ruby", "Ruby"),
    ("rails", "Ruby on Rails"),
    ("postgres", "PostgreSQL"),
    ("postgresql", "PostgreSQL"),
    ("mysql", "MySQL"),
    ("sqlite", "SQLite"),
    ("mongodb", "MongoDB"),
    ("redis", "Redis"),
    ("graphql", "GraphQL"),
    ("grpc", "gRPC"),
    ("rest api", "REST API"),
    ("docker", "Docker"),
    ("kubernetes", "Kubernetes"),
    ("k8s", "Kubernetes"),
    ("terraform", "Terraform"),
    ("github actions", "GitHub Actions"),
    ("aws", "AWS"),
    ("gcp", "GCP"),
    ("azure", "Azure"),
    ("jest", "Jest"),
    ("vitest", "Vitest"),
    ("playwright", "Playwright"),
    ("cypress", "Cypress"),
    ("sqlalchemy", "SQLAlchemy"),
    ("prisma", "Prisma"),
    ("pydantic", "Pydantic"),
    ("oauth", "OAuth"),
    ("jwt", "JWT"),
)

_CONSTRAINT_CUES: tuple[str, ...] = (
    "don't",
    "dont",
    "do not",
    "must not",
    "should not",
    "shouldn't",
    "cannot",
    "can't",
    "without",
    "never",
    "avoid",
    "keep ",
    "preserve",
    "backward compatible",
    "backwards compatible",
    "no breaking",
    "zero dependency",
    "zero dependencies",
    "no external",
    "only touch",
    "only modify",
    "minimal diff",
    "under ",
    "within ",
    "at most ",
    "at least ",
)

_HIGH_RISK_KEYWORDS: tuple[str, ...] = (
    "auth",
    "authentication",
    "authorization",
    "login",
    "password",
    "secret",
    "token",
    "jwt",
    "oauth",
    "crypto",
    "encrypt",
    "security",
    "permission",
    "rbac",
    "payment",
    "billing",
    "stripe",
    "migration",
    "migrate",
    "drop table",
    "delete",
    "production",
    "prod",
    "deploy",
    "schema",
    "database",
)

_MEDIUM_RISK_KEYWORDS: tuple[str, ...] = (
    "refactor",
    "api",
    "endpoint",
    "cache",
    "concurrency",
    "async",
    "thread",
    "config",
    "ci/cd",
    "pipeline",
    "docker",
    "performance",
    "retry",
    "webhook",
    "state",
)

_VAGUE_PATTERNS: tuple[str, ...] = (
    r"\b(?:fix|handle|improve|clean|optimize|update|change)\s+(?:it|this|that|things|stuff)\b",
    r"\bmake it (?:better|faster|nicer|cleaner|work|good|pretty|scalable)\b",
    r"\bsomehow\b",
    r"\bwhatever\b",
    r"\bstuff\b",
    r"\bthings\b",
    r"\bweird\b",
    r"\bbroken\b(?!\s+(?:when|after|if|on|in|for)\b)",
    r"\bdoesn'?t work\b(?!\s+(?:when|after|if|on|in|for)\b)",
)

_KNOWN_FILENAMES = {
    "dockerfile",
    "makefile",
    "readme",
    "readme.md",
    "pyproject.toml",
    "package.json",
    "cargo.toml",
    "go.mod",
    "requirements.txt",
    "setup.py",
    "gemfile",
    ".gitignore",
    ".env",
}

_FILE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_/:])"
    r"(?:"
    r"(?:\./|\.\./)?(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,10}"
    r"|(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.(?:py|pyi|js|jsx|ts|tsx|mjs|cjs|go|rs|java|kt|rb|php|c|cc|cpp|h|hpp|cs|swift|sql|md|json|ya?ml|toml|ini|cfg|env|sh|bash|zsh|html|css|scss|vue|svelte|xml|txt)"
    r")",
    re.IGNORECASE,
)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item.strip())
    return result


def _strip_slop(text: str) -> str:
    """Remove conversational filler and slop phrases while preserving technical content."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return ""

    # Remove multi-word filler phrases first.
    for phrase in _SLOP_PHRASES:
        pattern = re.compile(rf"(?i)\b{re.escape(phrase)}\b[,!.?]*")
        cleaned = pattern.sub(" ", cleaned)

    # Remove standalone filler words.
    word_alt = "|".join(re.escape(word) for word in _SLOP_SINGLE_WORDS)
    cleaned = re.sub(rf"(?i)\b(?:{word_alt})\b[,]*", " ", cleaned)

    # Clean up punctuation artifacts and whitespace.
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([,;:])\s*\1+", r"\1", cleaned)
    cleaned = re.sub(r"^\s*[,.;:!?\-–—]+\s*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_files(text: str) -> list[str]:
    """Extract likely file paths mentioned in the prompt."""
    found: list[str] = []
    # Mask URLs so domain names like api.openai.com aren't misread as files.
    masked = re.sub(r"https?://\S+", " ", text)

    for match in _FILE_PATH_RE.finditer(masked):
        candidate = match.group(0).strip(".,;:()[]{}<>'\"")
        # Avoid matching dotted tech names like Next.js or Node.js.
        if candidate.lower() in {"node.js", "next.js", "vue.js", "nuxt.js", "react.js", "express.js"}:
            continue
        if candidate.startswith("v") and re.fullmatch(r"v\d+(?:\.\d+)+", candidate):
            continue
        found.append(candidate)

    for token in re.findall(r"[A-Za-z0-9_.-]+", masked):
        if token.lower() in _KNOWN_FILENAMES:
            found.append(token)

    return _dedupe(found)


def _extract_tech_stack(text: str) -> list[str]:
    """Detect programming languages, frameworks, and tools mentioned in text."""
    lowered = text.lower()
    found: list[str] = []

    for needle, label in _TECH_PATTERNS:
        if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", lowered):
            found.append(label)

    # Special short token check for Go ("in go", "go service", "go module").
    if re.search(r"\b(?:in go|golang|go\s+(?:service|cli|api|server|module|package|handler|test))\b", lowered):
        found.append("Go")

    return _dedupe(found)


def _classify_task_type(cleaned_text: str, raw_text: str) -> str:
    """Classify the prompt into a canonical task_type."""
    combined = f"{cleaned_text} {raw_text}".lower()
    scores: dict[str, int] = {task_type: 0 for task_type in VALID_TASK_TYPES}

    for task_type, keywords in _TASK_KEYWORDS.items():
        for kw in keywords:
            if " " in kw or "/" in kw or "'" in kw:
                if kw in combined:
                    scores[task_type] += 2
            elif re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", combined):
                scores[task_type] += 1

    # Tie-breaking preference order: explicit bugfix/test/docs/review/refactor/infra/research over feature.
    priority = ("bugfix", "test", "docs", "review", "refactor", "infra", "research", "feature")
    best_type = "feature"
    best_score = 0
    for task_type in priority:
        if scores[task_type] > best_score:
            best_score = scores[task_type]
            best_type = task_type

    return best_type


def _split_clauses(cleaned_text: str) -> list[str]:
    """Split cleaned text into meaningful requirement/constraint clauses."""
    if not cleaned_text:
        return []
    parts = re.split(
        r"(?:[.!?]+(?:\s+|$)|\n+|;\s+|\s+\band also\b\s+|\s+\balso\b\s+)",
        cleaned_text,
        flags=re.IGNORECASE,
    )
    clauses: list[str] = []
    for part in parts:
        clause = part.strip(" ,;-")
        if len(clause) >= 4:
            clauses.append(clause[0].upper() + clause[1:])
    return _dedupe(clauses)


def _extract_requirements_and_constraints(
    cleaned_text: str, raw_text: str, task_type: str
) -> tuple[list[str], list[str]]:
    """Separate actionable requirements from explicit constraints."""
    clauses = _split_clauses(cleaned_text)
    requirements: list[str] = []
    constraints: list[str] = []

    for clause in clauses:
        lowered = clause.lower()
        # Split inline "without ..." or "don't ..." trailing constraint hints when possible.
        if any(cue in lowered for cue in _CONSTRAINT_CUES):
            constraints.append(clause)
        else:
            requirements.append(clause)

    # Also scan raw text for explicit negative clauses that slop stripping might shorten.
    raw_matches = re.findall(
        r"\b((?:don'?t|do not|never|without|must not|avoid|no breaking)\s+[^.!?\n;,]+)",
        raw_text,
        flags=re.IGNORECASE,
    )
    for match in raw_matches:
        normalized = _strip_slop(match)
        if len(normalized) >= 5:
            constraints.append(normalized[0].upper() + normalized[1:])

    requirements = _dedupe(requirements)
    constraints = _dedupe(constraints)

    if not requirements and cleaned_text:
        requirements = [cleaned_text[0].upper() + cleaned_text[1:]]
    if not requirements:
        requirements = [f"Clarify and complete the requested {task_type} change."]

    if not constraints:
        constraints = [
            "Keep changes minimal, focused, and scoped to the task.",
            "Do not introduce breaking changes to existing public interfaces unless explicitly requested.",
        ]

    return requirements, constraints


def _synthesize_intent_and_summary(cleaned_text: str, task_type: str, files: list[str]) -> tuple[str, str]:
    """Produce concise intent and one-line summary strings."""
    if not cleaned_text:
        return (
            f"Execute a {task_type} task (details need clarification).",
            "Empty or underspecified prompt requiring clarification.",
        )

    sentence = cleaned_text.rstrip(".!?")
    sentence = sentence[0].upper() + sentence[1:]
    summary = sentence if len(sentence) <= 120 else sentence[:117].rstrip() + "..."

    if files:
        intent = f"[{task_type}] {sentence} (targeting {', '.join(files[:3])})."
    else:
        intent = f"[{task_type}] {sentence}."
    return intent, summary


def _build_scope(files: list[str], task_type: str, tech_stack: list[str]) -> list[str]:
    """Derive explicit scope bullets."""
    scope: list[str] = []
    if files:
        scope.append(f"Primary files: {', '.join(files)}")
    else:
        scope.append(f"Locate relevant modules for this {task_type} task before editing.")
    if tech_stack:
        scope.append(f"Relevant technologies: {', '.join(tech_stack)}")
    if task_type == "bugfix":
        scope.append("Identify root cause, apply targeted fix, and add regression coverage.")
    elif task_type == "refactor":
        scope.append("Restructure targeted code while preserving observable behavior.")
    elif task_type == "docs":
        scope.append("Update documentation to match current implementation and usage.")
    elif task_type == "test":
        scope.append("Add or update automated tests covering target behavior and edge cases.")
    elif task_type == "review":
        scope.append("Inspect code for defects, edge cases, maintainability, and security issues.")
    elif task_type == "infra":
        scope.append("Update configuration/automation safely and validate syntax and execution.")
    elif task_type == "research":
        scope.append("Analyze the codebase and report findings without making unintended edits.")
    else:
        scope.append("Implement the requested behavior following existing repository patterns.")
    return scope


def _build_acceptance_criteria(task_type: str, files: list[str], test_runner: str | None) -> list[str]:
    """Synthesize concrete, testable acceptance criteria."""
    criteria: list[str] = []
    if task_type == "bugfix":
        criteria.append("Root cause of the reported issue is identified and clearly explained.")
        criteria.append("The bug is resolved with a minimal fix and no unrelated modifications.")
        criteria.append("A regression test reproduces the failure before the fix and passes after.")
    elif task_type == "feature":
        criteria.append("Requested functionality works end-to-end for the primary happy path.")
        criteria.append("Invalid inputs and edge cases are handled cleanly with clear errors.")
        criteria.append("Automated tests cover the new behavior and pass.")
    elif task_type == "refactor":
        criteria.append("Existing behavior and public interfaces remain unchanged.")
        criteria.append("Target code is simpler, clearer, and follows repository conventions.")
        criteria.append("All existing tests continue to pass without regression.")
    elif task_type == "test":
        criteria.append("New tests cover both nominal paths and boundary/error cases.")
        criteria.append("Tests are deterministic, isolated, and follow existing test conventions.")
    elif task_type == "docs":
        criteria.append("Documentation is accurate, concise, and verified against actual code/CLI behavior.")
        criteria.append("Commands, flags, and examples are valid and runnable.")
    elif task_type == "review":
        criteria.append("Findings are prioritized by severity with specific file/line references.")
        criteria.append("Each finding includes a concrete remediation recommendation.")
    elif task_type == "infra":
        criteria.append("Configuration/workflow changes pass syntax or dry-run validation.")
        criteria.append("No secrets or hardcoded credentials are committed.")
    else:
        criteria.append("Findings are grounded in concrete code references rather than assumptions.")
        criteria.append("Tradeoffs and recommended next steps are clearly summarized.")

    if files:
        criteria.append(f"Changes are strictly focused on {', '.join(files[:4])} (and directly related tests).")

    if test_runner:
        criteria.append(f"Verification command passes: `{test_runner}`.")
    else:
        criteria.append("Relevant automated tests and checks pass without errors.")

    return criteria


def _detect_ambiguities(raw_prompt: str, cleaned_text: str, task_type: str, files: list[str]) -> list[str]:
    """Flag real ambiguities in the raw prompt."""
    ambiguities: list[str] = []
    lowered = raw_prompt.lower()
    words = cleaned_text.split()

    if len(words) < 5:
        ambiguities.append("Prompt is very brief; exact goal, inputs, and expected behavior are underspecified.")

    for pattern in _VAGUE_PATTERNS:
        if re.search(pattern, lowered):
            ambiguities.append(
                "Contains vague phrasing without concrete failure details or target state (specify expected vs. actual behavior)."
            )
            break

    if not files and task_type in {"bugfix", "refactor", "test", "review"}:
        ambiguities.append("No specific file, module, or symbol was referenced; confirm the exact target location.")

    if task_type == "bugfix" and not any(
        hint in lowered for hint in ("error", "exception", "traceback", "when ", "after ", "repro", "status", "500", "404")
    ):
        ambiguities.append("No error message, reproduction steps, or trigger condition provided for the bug.")

    if task_type == "feature" and not any(
        hint in lowered for hint in ("accept", "should", "return", "output", "display", "must", "criteria", "format")
    ):
        ambiguities.append("Success criteria and expected output/UX contract are not explicitly defined.")

    return _dedupe(ambiguities)


def _build_assumptions(context_hints: dict[str, str], task_type: str) -> list[str]:
    """Record sensible engineering assumptions."""
    assumptions = [
        "Follow existing repository architecture, naming, and style conventions.",
        "Keep changes self-contained and avoid introducing unnecessary dependencies.",
    ]
    if "test_runner" in context_hints:
        assumptions.append(f"Use the detected test runner (`{context_hints['test_runner']}`) for verification.")
    if "languages" in context_hints:
        assumptions.append(f"Target the repository's detected stack ({context_hints['languages']}).")
    if task_type == "bugfix":
        assumptions.append("Prefer reproducing the issue locally before applying a fix.")
    return _dedupe(assumptions)


def _assess_risk_level(raw_prompt: str, cleaned_text: str, task_type: str) -> str:
    """Assign risk_level: low | medium | high."""
    lowered = f"{raw_prompt} {cleaned_text}".lower()
    if any(kw in lowered for kw in _HIGH_RISK_KEYWORDS):
        return "high"
    if task_type in {"infra", "refactor"}:
        return "medium"
    if any(kw in lowered for kw in _MEDIUM_RISK_KEYWORDS):
        return "medium"
    if task_type in {"docs", "test", "research", "review"}:
        return "low"
    return "medium" if len(cleaned_text.split()) > 12 else "low"


def _read_git_branch(repo: Path) -> str | None:
    """Safely detect current git branch without raising."""
    git_dir = repo / ".git"
    if not git_dir.exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        branch = proc.stdout.strip()
        if proc.returncode == 0 and branch:
            return branch
    except (OSError, subprocess.SubprocessError):
        pass

    # Fallback: read .git/HEAD directly.
    head_file = git_dir / "HEAD" if git_dir.is_dir() else None
    if head_file and head_file.is_file():
        try:
            content = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if content.startswith("ref: refs/heads/"):
                return content.removeprefix("ref: refs/heads/")
            if content:
                return content[:12]
        except OSError:
            pass
    return None


def inspect_repo(repo_path: str | None) -> dict[str, str]:
    """Safely inspect a repository directory for lightweight context hints.

    Never crashes on missing, invalid, or unreadable paths.
    """
    if not repo_path:
        return {}

    try:
        repo = Path(repo_path).expanduser().resolve()
        if not repo.exists() or not repo.is_dir():
            return {}
    except OSError:
        return {}

    hints: dict[str, str] = {"repo_name": repo.name}
    languages: list[str] = []
    frameworks: list[str] = []
    manifests: list[str] = []
    test_runner: str | None = None

    # Python manifests
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        manifests.append("pyproject.toml")
        languages.append("Python")
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="ignore"))
            project_deps = " ".join(str(d) for d in data.get("project", {}).get("dependencies", []))
            opt_deps = data.get("project", {}).get("optional-dependencies", {})
            all_deps = (project_deps + " " + json.dumps(opt_deps)).lower()
            for needle, label in (
                ("fastapi", "FastAPI"),
                ("flask", "Flask"),
                ("django", "Django"),
                ("pydantic", "Pydantic"),
                ("sqlalchemy", "SQLAlchemy"),
                ("typer", "Typer"),
                ("click", "Click"),
                ("pytest", "pytest"),
            ):
                if needle in all_deps:
                    frameworks.append(label)
            if "pytest" in all_deps or "tool.pytest" in json.dumps(data.get("tool", {})).lower():
                test_runner = "pytest"
        except (OSError, tomllib.TOMLDecodeError, ValueError):
            pass

    if (repo / "requirements.txt").is_file():
        manifests.append("requirements.txt")
        languages.append("Python")

    if (repo / "setup.py").is_file():
        manifests.append("setup.py")
        languages.append("Python")

    # JavaScript / TypeScript manifests
    pkg_json = repo / "package.json"
    if pkg_json.is_file():
        manifests.append("package.json")
        languages.append("JavaScript/TypeScript" if (repo / "tsconfig.json").is_file() else "JavaScript")
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            deps = {}
            if isinstance(data.get("dependencies"), dict):
                deps.update(data["dependencies"])
            if isinstance(data.get("devDependencies"), dict):
                deps.update(data["devDependencies"])
            dep_keys = " ".join(deps.keys()).lower()
            for needle, label in (
                ("next", "Next.js"),
                ("react", "React"),
                ("vue", "Vue"),
                ("svelte", "Svelte"),
                ("express", "Express"),
                ("tailwindcss", "Tailwind CSS"),
                ("vitest", "Vitest"),
                ("jest", "Jest"),
                ("playwright", "Playwright"),
            ):
                if needle in dep_keys:
                    frameworks.append(label)
            scripts = data.get("scripts", {})
            if isinstance(scripts, dict) and scripts.get("test") and not test_runner:
                test_runner = "npm test"
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    if (repo / "tsconfig.json").is_file():
        manifests.append("tsconfig.json")
        languages.append("TypeScript")

    # Rust
    if (repo / "Cargo.toml").is_file():
        manifests.append("Cargo.toml")
        languages.append("Rust")
        if not test_runner:
            test_runner = "cargo test"

    # Go
    if (repo / "go.mod").is_file():
        manifests.append("go.mod")
        languages.append("Go")
        if not test_runner:
            test_runner = "go test ./..."

    # Java / Ruby
    if (repo / "pom.xml").is_file():
        manifests.append("pom.xml")
        languages.append("Java")
        if not test_runner:
            test_runner = "mvn test"
    elif (repo / "build.gradle").is_file() or (repo / "build.gradle.kts").is_file():
        manifests.append("build.gradle")
        languages.append("Java/Kotlin")
        if not test_runner:
            test_runner = "./gradlew test"

    if (repo / "Gemfile").is_file():
        manifests.append("Gemfile")
        languages.append("Ruby")
        if not test_runner:
            test_runner = "bundle exec rspec"

    # Fallback Python test runner detection when tests/ exists without pytest config
    if not test_runner and "Python" in languages and (repo / "tests").is_dir():
        test_runner = "python3 -m unittest discover -s tests -v"

    # Fallback Python detection when src/ contains .py files even without manifests
    if not languages:
        try:
            if any(repo.glob("src/**/*.py")) or any(repo.glob("*.py")):
                languages.append("Python")
                if (repo / "tests").is_dir() and not test_runner:
                    test_runner = "python3 -m unittest discover -s tests -v"
        except OSError:
            pass

    if languages:
        hints["languages"] = ", ".join(_dedupe(languages))
    if frameworks:
        hints["frameworks"] = ", ".join(_dedupe(frameworks))
    if manifests:
        hints["manifests"] = ", ".join(_dedupe(manifests))
    if test_runner:
        hints["test_runner"] = test_runner

    branch = _read_git_branch(repo)
    if branch:
        hints["git_branch"] = branch

    return hints


def analyze_prompt(
    raw_prompt: str,
    context: dict[str, str] | None = None,
    repo_path: str | None = None,
) -> PromptSpec:
    """Compile a messy/vague prompt into a structured PromptSpec."""
    original = (raw_prompt or "").strip()
    cleaned = _strip_slop(original)

    context_hints = inspect_repo(repo_path)
    if context:
        for key, value in context.items():
            if value is not None:
                context_hints[str(key)] = str(value)

    task_type = _classify_task_type(cleaned, original)
    files_mentioned = _extract_files(original)
    tech_stack = _extract_tech_stack(original)

    # Enrich tech stack gently from repo inspection hints if present.
    if "languages" in context_hints and not tech_stack:
        tech_stack = _dedupe([item.strip() for item in context_hints["languages"].split(",") if item.strip()])
    elif "languages" in context_hints:
        repo_langs = [item.strip() for item in context_hints["languages"].split(",") if item.strip()]
        tech_stack = _dedupe(tech_stack + repo_langs)

    intent, summary = _synthesize_intent_and_summary(cleaned, task_type, files_mentioned)
    requirements, constraints = _extract_requirements_and_constraints(cleaned, original, task_type)
    scope = _build_scope(files_mentioned, task_type, tech_stack)
    acceptance_criteria = _build_acceptance_criteria(task_type, files_mentioned, context_hints.get("test_runner"))
    ambiguities = _detect_ambiguities(original, cleaned, task_type, files_mentioned)
    assumptions = _build_assumptions(context_hints, task_type)
    risk_level = _assess_risk_level(original, cleaned, task_type)

    return PromptSpec(
        raw_prompt=original,
        intent=intent,
        summary=summary,
        task_type=task_type,
        scope=scope,
        requirements=requirements,
        constraints=constraints,
        acceptance_criteria=acceptance_criteria,
        ambiguities=ambiguities,
        assumptions=assumptions,
        context_hints=context_hints,
        files_mentioned=files_mentioned,
        tech_stack=tech_stack,
        risk_level=risk_level,
    )
