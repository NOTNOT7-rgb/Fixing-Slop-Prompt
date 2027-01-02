# Contributing

Thanks for your interest in contributing to `slopfix`!

## Setup

```bash
git clone https://github.com/NOTNOT7-rgb/Fixing-Slop-Prompt.git
cd Fixing-Slop-Prompt
pip install -e ".[dev]"
```

`slopfix` has **zero required runtime dependencies** — keep runtime code in `src/slopfix/` pure Python 3.11+ standard library.

## Running Checks

Before opening a pull request, make sure lint, unit tests, and evals all pass:

```bash
ruff check src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m unittest tests/evals/test_slop_evals.py -v
```

## Submitting a Pull Request

1. Create a focused branch for **one** change (avoid bundling unrelated edits in a single PR).
2. Add or update unit tests for your change.
3. Keep PR titles and descriptions accurate to the files touched.
4. Ensure GitHub Actions CI (`CI (Python 3.11)` and `CI (Python 3.12)`) passes.
