# Contributing to promptlint

Thanks for helping make prompt code safer! Contributions of all sizes are welcome.

## Dev setup

Python 3.11+ is required. No runtime or test dependencies are needed.

```bash
git clone https://github.com/pop123-ux/promptlint.git
cd promptlint
python tests/test_rules.py
python -m unittest discover -s tests -p test_cli.py
python -m promptlint examples/
```

CI runs both suites on Python 3.11 and 3.13 and checks the installed CLI.

## How a rule works

The `Rule` dataclass in `promptlint/core.py` has four fields:
`code`, `description`, `severity`, and `check`. The check function takes
source text and a resolved `Config` and yields one-based line numbers.
The engine iterates `RULES`, skips disabled rules, applies inline suppression,
and builds findings. A detector does not need to implement filtering or printing.

```python
def _check_placeholder(text, config):
    for line, source in enumerate(text.splitlines(), 1):
        if "TODO_PROMPT" in source:
            yield line

RULES["PL900"] = Rule(
    "PL900", "Unfinished prompt.", "warning", _check_placeholder
)
```

For a built-in rule, add the detector and a unique code to the registry in
`core.py`, add positive/negative tests in `tests/test_rules.py`, and document
it in the README. Custom rules may also be registered in-process using the
public Python API; they are not automatically discovered from other packages.

## Severity and configuration

- `error`: blocks normal CI; reserve for strong risk signals.
- `warning`: likely problem worth reviewing.
- `info`: maintainability guidance.

Strict mode fails for every severity. The CLI orders results by severity, file,
line, and code. Its JSON schema contains file, line, code, severity, and message.

The nearest caller-side `pyproject.toml` may set
`[tool.promptlint]` keys `disable` (array of rule codes) and
`max_prompt_length` (positive integer, default 200). CLI threshold overrides
the file; CLI ignore adds disabled rules; select only narrows enabled rules.
`--no-config` bypasses file discovery. Keep validation and loading in
`config.py` and add tests for any new setting.

## Guidelines

- High signal beats high coverage. A noisy linter gets disabled.
- No runtime dependencies — keep it stdlib-only.
- Never put real secrets in examples or tests; use obvious fakes.
- Preserve rule codes and machine-readable output compatibility where possible.

## Reporting issues

Found a false positive, false negative, or have a rule idea? Open an issue with a small code snippet that reproduces it.
