# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in `slopfix` (for example: command injection, prompt-injection bypass, secret leakage, or MCP path-allowlist bypass), **please do not open a public issue**.

Instead, report it privately using one of these methods:

1. **GitHub Private Vulnerability Reporting** (preferred): open a draft advisory via the repository's **Security → Report a vulnerability** tab on GitHub.
2. If private vulnerability reporting is unavailable, open a minimal issue asking for a private contact channel **without** posting exploit details, payloads, or credentials.

Please include:
- A concise description of the issue and potential impact.
- Steps to reproduce or a minimal proof of concept.
- The version or commit SHA affected.

We will acknowledge reports as quickly as possible and coordinate a fix before public disclosure.

## Supported Versions

Only the latest commit on `main` (currently `0.1.x`) receives security fixes.
