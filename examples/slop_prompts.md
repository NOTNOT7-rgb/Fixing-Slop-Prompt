# Slop Prompt Examples

Three realistic, messy prompts translated with `slopfix` **offline deterministic mode** (no API key). Every output below is verbatim `stdout` from running the CLI (`stderr` prints `[mode: offline deterministic template — pass --llm for AI rewrite]`).

For cleaner prose and tighter engineering steps, pass `--llm` with a configured provider (see [README.md](../README.md#optional-llm-refinement)).

---

## 1. Bugfix → Claude Code (`-t claude-code`)

Command:

```bash
PYTHONPATH=src python3 -m slopfix translate "bro plz fix my login bug its kinda broken in src/auth.py somehow tokens expire weird and users get kicked out randomly just make it work asap" -t claude-code
```

Verbatim `stdout`:

```xml
<objective>
  Fix my login bug its broken in src/auth.py tokens expire weird and users get kicked out randomly
</objective>

<context>
  - Task type: bugfix
  - Risk level: high
  - Files mentioned: src/auth.py
  - Scope: Primary files: src/auth.py; Identify root cause, apply targeted fix, and add regression coverage
</context>

<requirements>
  - Inspect `src/auth.py` and isolate the root cause of the reported failure.
  - Apply a minimal, targeted fix in `src/auth.py` and add regression coverage.
</requirements>

<constraints>
  - Keep changes minimal, focused, and scoped to the task.
  - Do not introduce breaking changes to existing public interfaces unless explicitly requested.
</constraints>

<verification>
  - Root cause of the reported issue is identified and clearly explained.
  - The bug is resolved with a minimal fix and no unrelated modifications.
  - A regression test reproduces the failure before the fix and passes after.
  - Changes are strictly focused on src/auth.py (and directly related tests).
  - Relevant automated tests and checks pass without errors.
</verification>

<open_questions>
  - Clarify: Contains vague phrasing without concrete failure details or target state (specify expected vs. actual behavior).
  - Clarify: No error message, reproduction steps, or trigger condition provided for the bug.
  - Assumption: Follow existing repository architecture, naming, and style conventions.
  - Assumption: Keep changes self-contained and avoid introducing unnecessary dependencies.
  - Assumption: Prefer reproducing the issue locally before applying a fix.
</open_questions>
```

---

## 2. New Feature → Antigravity (`-t antigravity`)

Command:

```bash
PYTHONPATH=src python3 -m slopfix translate "hey can u add rate limiting to the api endpoints in src/api/routes.py maybe use redis or in memory whatever works best so bots dont spam login and return 429" -t antigravity
```

Verbatim `stdout`:

```markdown
# Task Brief: Feature

## Objective
Can u add rate limiting to the api endpoints in src/api/routes.py use redis or in memory works best so bots

## Repository Context
- Task type: feature
- Risk level: high
- Tech stack: Redis
- Files mentioned: src/api/routes.py
- Scope: Primary files: src/api/routes.py; Relevant technologies: Redis; Implement the requested behavior following existing repository patterns

## Step-by-Step Plan
1. Inspect the relevant code in src/api/routes.py and surrounding modules.
2. Design the minimal implementation that fits existing repository conventions.
3. Implement the required changes (2 explicit requirement(s)).
4. Verify: Run the project's existing test suite and relevant checks.

## Requirements
- Implement the requested behavior in `src/api/routes.py` following existing repository patterns.
- Handle invalid inputs and edge cases cleanly with clear error messages.

## Constraints & Guardrails
- Dont spam login and return 429

## Verification & Acceptance Criteria
- [ ] Requested functionality works end-to-end for the primary happy path.
- [ ] Invalid inputs and edge cases are handled cleanly with clear errors.
- [ ] Automated tests cover the new behavior and pass.
- [ ] Changes are strictly focused on src/api/routes.py (and directly related tests).
- [ ] Relevant automated tests and checks pass without errors.

## Open Questions / Assumptions
- **Question:** Contains vague phrasing without concrete failure details or target state (specify expected vs. actual behavior).
- **Assumption:** Follow existing repository architecture, naming, and style conventions.
- **Assumption:** Keep changes self-contained and avoid introducing unnecessary dependencies.
```

---

## 3. Refactor → Codex CLI (`-t codex`)

Command:

```bash
PYTHONPATH=src python3 -m slopfix translate "src/billing/processor.py is getting super messy and huge plz clean it up refactor the charge logic so its easier to read and test without breaking anything" -t codex
```

Verbatim `stdout`:

```markdown
TASK (REFACTOR | risk=high):
Src/billing/processor.py is getting messy and huge clean it up refactor the charge logic so its easier to read and test

FILES:
src/billing/processor.py

REQUIREMENTS:
1. Identify complexity or duplication in `src/billing/processor.py` and plan a minimal restructure.
2. Refactor `src/billing/processor.py` while preserving observable behavior and public interfaces.

CONSTRAINTS:
- Without breaking anything

ACCEPTANCE CRITERIA:
- Existing behavior and public interfaces remain unchanged.
- Target code is simpler, clearer, and follows repository conventions.
- All existing tests continue to pass without regression.
- Changes are strictly focused on src/billing/processor.py (and directly related tests).
- Relevant automated tests and checks pass without errors.

EXECUTION PROTOCOL:
1. Inspect the relevant code and tests before editing.
2. Apply minimal, idiomatic edits that meet every requirement above.
3. Run verification: Run the project's existing test suite and relevant checks.
4. Summarize changed files and exact verification results.

AMBIGUITIES TO NOTE:
- Contains vague phrasing without concrete failure details or target state (specify expected vs. actual behavior).

ASSUMPTIONS:
- Follow existing repository architecture, naming, and style conventions.
- Keep changes self-contained and avoid introducing unnecessary dependencies.
```
