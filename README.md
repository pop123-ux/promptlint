<div align="center">

# 🧹 promptlint

**ESLint for your LLM prompts.**

You lint your code. Why not the prompts your code sends to the model?
`promptlint` is a tiny, zero-dependency linter that catches **prompt-injection risks, missing token limits, hardcoded secrets, and prompt anti-patterns** — before they ship.

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![Pre-commit](https://img.shields.io/badge/pre--commit-ready-orange)

⭐ **If this catches even one bug for you, star the repo so others find it.**

[![CI](https://github.com/pop123-ux/promptlint/actions/workflows/ci.yml/badge.svg)](https://github.com/pop123-ux/promptlint/actions/workflows/ci.yml)

</div>

---

## Why?

Prompts are code now — but nothing checks them. The same string gets shipped with user input glued straight into it (hello, prompt injection), no `max_tokens` (hello, surprise bill), and a hardcoded `sk-...` key two lines up. `promptlint` is the linter for exactly that.

```text
$ promptlint app.py
app.py:6:1:  PL003 error    Hardcoded API key/secret — move it to an environment variable.
app.py:11:1: PL001 warning  Untrusted input is interpolated into a prompt — delimit or validate it.
app.py:19:1: PL002 warning  LLM call has no token limit (max_tokens) — set one to cap cost.
app.py:20:1: PL005 info     Hardcoded model id — centralize it in config so models are easy to swap.

promptlint: 4 issue(s) in 1 file(s) — 1 error, 2 warning, 1 info
```

## Install

Requires Python 3.11 or newer (for standard-library TOML parsing). No runtime dependencies.

```bash
pip install llm-promptlint
```

> The PyPI package is **`llm-promptlint`** (the name `promptlint` was taken); the command and import stay `promptlint`.

Or run straight from source (no dependencies, pure stdlib):

```bash
git clone https://github.com/pop123-ux/promptlint.git
cd promptlint && python -m promptlint path/to/your/code
```

## Usage

```bash
promptlint .                       # lint the current project
promptlint app.py prompts/         # lint specific files/dirs
promptlint . --strict              # fail on warnings too (great for CI)
promptlint . --select PL001,PL003  # only these rules
promptlint . --ignore PL005        # everything except this rule
promptlint --list-rules            # show all rules
promptlint . --format json         # machine-readable findings
promptlint . --no-config           # ignore project settings
promptlint . --max-prompt-length 300 # override PL004 threshold
```

Exit codes: **0** for a clean scan (or non-error findings without `--strict`), **1** for errors or any finding in strict mode, and **2** for invalid arguments/configuration or unreadable explicit inputs. Both formats use the same exit codes.

### Suppress a line

```python
api_key = "sk-..."  # promptlint: disable=PL003
prompt = f"..."     # promptlint: disable   (silences all rules on this line)
```

### Project configuration

Create or edit `pyproject.toml`:

```toml
[tool.promptlint]
disable = ["PL004"]
max_prompt_length = 300
```

The CLI searches from the working directory upward and uses the nearest
`pyproject.toml` (defaults if it has no promptlint table or no file is found).
Run the command from the project directory, even when scanning files elsewhere.
`max_prompt_length` is the minimum character count for PL004 (default 200;
positive integers only). `--max-prompt-length` overrides it.
`--ignore` adds to the configured disabled rules; `--select` narrows the
remaining enabled rules and does not re-enable disabled rules. Inline
suppression still applies. Use `--no-config` to skip discovery entirely.
Malformed settings produce an error on stderr.

### JSON output

`promptlint app.py --format json` prints a single array of findings to stdout,
without a text summary or ANSI colors. An empty scan returns `[]`.

```json
[
  {
    "file": "app.py",
    "line": 6,
    "code": "PL003",
    "severity": "error",
    "message": "Hardcoded API key/secret — move it to an environment variable."
  }
]
```

Both text and JSON list errors first, then warnings and informational findings,
with file, line and rule code as tie-breakers. Line numbers are one-based.
`--list-rules --format json` instead emits rule metadata (code, severity,
description).

### How a rule works

Each `Rule` dataclass stores a code, description, severity and a check function.
The check receives the source text and resolved `Config`, and yields one-based
line numbers. The registry drives detection and rule listing; the engine handles
project/inline suppression and converts matches into `Finding` objects.

- **error**: blocks CI by default (for example, a likely hardcoded secret).
- **warning**: potential correctness, cost or security risk; fails with strict mode.
- **info**: maintainability guidance; also fails with strict mode.

To register a custom rule in Python:

```python
from promptlint import Rule, RULES, lint_text

def check_placeholder(text, config):
    for line, source in enumerate(text.splitlines(), 1):
        if "TODO_PROMPT" in source:
            yield line

RULES["PL900"] = Rule("PL900", "Unfinished prompt.", "warning", check_placeholder)
findings = lint_text("TODO_PROMPT")
```

This registration is in-process; external plugins are not auto-loaded.
See [CONTRIBUTING](CONTRIBUTING.md) to add a built-in rule.

## The rules

| Code | Severity | Catches |
|------|----------|---------|
| **PL001** | warning | Untrusted input (`user_input`, `request.*`, `argv`, …) interpolated/concatenated into a prompt — **prompt-injection risk**. |
| **PL002** | warning | LLM completion call with **no `max_tokens`** — uncapped cost and output. |
| **PL003** | error | **Hardcoded API key/secret** (`sk-`, `sk-ant-`, `AIza…`, `ghp_…`, …). |
| **PL004** | warning | Long prompt with **no output-format instruction** (no JSON/schema/structure). |
| **PL005** | info | **Hardcoded model id** (`gpt-…`, `claude-…`, `gemini-…`) instead of config. |
| **PL006** | info | `messages[]` with a user role but **no system role**. |

High-signal by design: the checks use language-agnostic heuristics on source and text files, not a complete parser or security proof. False positives and missed findings are possible.

## Use as a pre-commit hook

Add to your `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/pop123-ux/promptlint
    rev: v0.1.0
    hooks:
      - id: promptlint
```

The hook scans matching files at commit time. Findings are heuristic signals, not a guarantee of prompt security.

## Use in CI (GitHub Actions)

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.x" }
- run: pip install llm-promptlint
- run: promptlint . --strict
```

## Roadmap

- More rules: temperature sanity, retry/backoff, PII in prompts, system-prompt leakage
- Per-rule auto-fix suggestions

PRs welcome — see [CONTRIBUTING](CONTRIBUTING.md). New rule ideas are especially appreciated.

## License

[MIT](LICENSE)

---

<div align="center">

Built by [**@pop123-ux**](https://github.com/pop123-ux) · Lint your prompts. Ship with confidence. ⭐

</div>
