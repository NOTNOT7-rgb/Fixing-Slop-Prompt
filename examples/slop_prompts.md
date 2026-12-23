# Slop Prompt Examples

Three realistic, messy prompts translated into structured, high-signal technical specifications for **Claude Code**, **Antigravity**, and **Codex CLI**.

---

## 1. Bugfix → Claude Code (`-t claude-code`)

### Raw slop prompt

```text
bro plz fix my login bug its kinda broken in src/auth.py somehow tokens expire weird and users get kicked out randomly just make it work asap
```

### Translated prompt

```xml
<objective>
Fix the authentication bug in src/auth.py where tokens expire unexpectedly and users are logged out prematurely.
</objective>

<context>
- Task type: bugfix
- Risk level: medium
- Files mentioned: src/auth.py
</context>

<requirements>
- Trace token issuance, TTL calculation, and expiration validation in src/auth.py.
- Identify the root cause of premature expiry / random logouts and apply the minimal fix.
- Preserve existing session and authentication error contracts for genuinely expired tokens.
</requirements>

<constraints>
- Keep changes minimal and scoped to the login/token expiration path.
- Do not introduce unrelated refactors or new dependencies.
</constraints>

<verification>
- Add or update regression tests covering token expiration boundaries and active sessions.
- Verify valid tokens remain accepted across normal requests while expired tokens are rejected.
- Run the authentication test suite and confirm it passes.
</verification>

<open_questions>
- What exact error, status code, or log line appears when users are kicked out?
- Are clock skew, timezone mismatches, or refresh-token rotation involved?
</open_questions>
```

---

## 2. New Feature → Antigravity (`-t antigravity`)

### Raw slop prompt

```text
hey can u add rate limiting to the api endpoints in src/api/routes.py maybe use redis or in memory whatever works best so bots dont spam login and return 429
```

### Translated prompt

```markdown
## Objective
Add rate limiting to API endpoints in `src/api/routes.py` to throttle abusive traffic (especially login) and return HTTP `429 Too Many Requests` when limits are exceeded.

## Repository Context
- Task type: feature
- Risk level: medium
- Files mentioned: `src/api/routes.py`
- Tech stack mentioned: Redis

## Step-by-Step Plan
1. Inspect `src/api/routes.py` and existing middleware/config patterns to confirm where request throttling belongs.
2. Design a clean rate-limiter interface (in-memory default for zero-infra local runs, or Redis backend if already configured in the repo).
3. Wire rate limiting onto target endpoints with stricter defaults for authentication routes.
4. Return HTTP `429` with clear retry metadata (`Retry-After` header) when a client exceeds the threshold.
5. Add unit/integration tests covering allowed requests, throttled requests, and window resets.

## Requirements
- Enforce configurable per-client request limits on API endpoints in `src/api/routes.py`.
- Return HTTP `429` when a client exceeds the configured limit.
- Avoid breaking existing endpoint response schemas for requests within limits.

## Constraints & Guardrails
- Follow existing repository conventions and avoid introducing unapproved dependencies.
- Keep configuration explicit (limit count, window duration, backend choice).
- Do not log sensitive headers, credentials, or raw tokens.

## Verification & Acceptance Criteria
- Requests under the limit succeed with unchanged status codes and payloads.
- Requests exceeding the limit receive HTTP `429`.
- Limits reset properly after the configured time window.
- Relevant automated tests pass cleanly.

## Open Questions / Assumptions
- **Open question:** Should rate limits be keyed by client IP, authenticated user ID, or both?
- **Open question:** Is Redis already available in this repository/deployment, or should this start with an in-memory store?
- **Assumption:** Use sensible, configurable defaults and isolate backend storage behind a small interface so Redis can be plugged in cleanly.
```

---

## 3. Refactor → Codex CLI (`-t codex`)

### Raw slop prompt

```text
src/billing/processor.py is getting super messy and huge plz clean it up refactor the charge logic so its easier to read and test without breaking anything
```

### Translated prompt

```markdown
Task: Refactor charge-processing logic in `src/billing/processor.py` to improve readability and testability without changing external behavior.
Type: refactor | Risk: medium

Target files:
- `src/billing/processor.py`

Directives:
1. Read `src/billing/processor.py` and map existing public functions, signatures, side effects, and error cases.
2. Extract cohesive helpers for validation, fee/total calculation, and gateway charge execution.
3. Preserve all existing public entrypoints, return values, and exception semantics.
4. Keep the diff strictly scoped to this refactor—no behavior changes, no unrelated edits, no new dependencies.
5. Add or run focused unit tests covering core charge paths and edge cases.

Acceptance criteria:
- Charge logic is decomposed into small, single-responsibility functions that are easy to test independently.
- Public API contracts in `src/billing/processor.py` remain unchanged.
- Existing and added billing tests pass with zero regressions.

Open questions / assumptions:
- Open question: Are there specific callers or integration tests outside `src/billing/` that depend on private helpers?
- Assumption: Only public interfaces must remain backwards-compatible; private helpers may be reorganized safely.
```
