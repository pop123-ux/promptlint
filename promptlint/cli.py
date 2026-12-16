"""Command-line interface for promptlint."""

import argparse
import json
from dataclasses import replace
import os
import sys

from . import __version__
from .core import lint_text, RULES
from .config import Config, load_config

SCAN_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs",
    ".java", ".go", ".rb", ".rs", ".php",
    ".prompt", ".txt", ".md", ".mdx", ".yaml", ".yml",
}
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".mypy_cache", ".tox", ".idea", ".next",
}

_COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[34m"}
_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"


def _iter_files(paths):
    for path in paths:
        if os.path.isfile(path):
            yield path
        elif os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(files):
                    if os.path.splitext(name)[1].lower() in SCAN_EXTENSIONS:
                        yield os.path.join(root, name)


def _color(enabled, severity, s):
    if not enabled:
        return s
    return _COLORS.get(severity, "") + s + _RESET


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:  # ensure non-ASCII output works on Windows consoles
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(
        prog="promptlint",
        description="ESLint for your LLM prompts. Catches prompt-injection risks, "
                    "missing token limits, and prompt anti-patterns.",
    )
    parser.add_argument("paths", nargs="*", default=["."],
                        help="Files or directories to lint (default: current dir).")
    parser.add_argument("--select", help="Comma-separated rule codes to check exclusively.")
    parser.add_argument("--ignore", help="Comma-separated rule codes to skip.")
    parser.add_argument("--strict", action="store_true",
                        help="Exit non-zero on warnings/info too, not just errors.")
    parser.add_argument("--max-prompt-length", type=int,
                        help="Min length for PL004 (overrides project config; default: 200).")
    parser.add_argument("--no-config", action="store_true", help="Ignore project configuration.")
    parser.add_argument("--format", choices=("text", "json"), default="text",
                        help="Output format (default: text).")
    parser.add_argument("--no-color", action="store_true", help="Disable colored output.")
    parser.add_argument("--list-rules", action="store_true", help="Print all rules and exit.")
    parser.add_argument("--version", action="version", version="promptlint " + __version__)
    args = parser.parse_args(argv)

    if args.list_rules:
        if args.format == "json":
            print(json.dumps([{"code": r.code, "severity": r.severity,
                               "description": r.description} for r in RULES.values()]))
        else:
            for rule in RULES.values():
                print("{}  {:<8}  {}".format(rule.code, rule.severity, rule.description))
        return 0

    try:
        config = Config() if args.no_config else load_config()
        if args.max_prompt_length is not None:
            config = replace(config, max_prompt_length=args.max_prompt_length)
    except ValueError as exc:
        parser.error(str(exc))

    select = {c.strip().upper() for c in args.select.split(",")} if args.select else None
    ignore = {c.strip().upper() for c in args.ignore.split(",")} if args.ignore else set()
    config = replace(config, disable=config.disable | ignore)
    use_color = args.format == "text" and not args.no_color and (
        (sys.stdout.isatty() and os.name != "nt") or bool(os.environ.get("FORCE_COLOR")))

    total = {"error": 0, "warning": 0, "info": 0}
    severity_rank = {level: i for i, level in enumerate(total)}
    records = []
    scanned = set()
    files_with_issues = 0

    for path in args.paths:
        if not os.path.exists(path):
            parser.error(f"path does not exist: {path}")

    for filepath in _iter_files(args.paths or ["."]):
        identity = os.path.normcase(os.path.realpath(filepath))
        if identity in scanned:
            continue
        scanned.add(identity)
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
                source = fh.read()
        except OSError as exc:
            parser.error(f"cannot read {filepath}: {exc}")

        findings = [f for f in lint_text(source, config=config)
                    if select is None or f.code in select]
        if findings:
            files_with_issues += 1
        for f in findings:
            total[f.severity] += 1
            records.append({"file": filepath, "line": f.line, "code": f.code,
                            "severity": f.severity, "message": f.message})

    records.sort(key=lambda f: (severity_rank[f["severity"]], f["file"],
                                f["line"], f["code"]))
    n = len(records)
    if args.format == "json":
        print(json.dumps(records, ensure_ascii=False))
    elif not n:
        print(_color(use_color, "info", "promptlint: no issues found ✅"))
    else:
        for f in records:
            loc = _color(use_color, f["severity"], "{}:{}:1".format(f["file"], f["line"]))
            tag = _color(use_color, f["severity"], "{} {}".format(f["code"], f["severity"]))
            print("{}: {} {}".format(loc, tag, f["message"]))
        summary = "promptlint: {} issue(s) in {} file(s) — {} error, {} warning, {} info".format(
            n, files_with_issues, total["error"], total["warning"], total["info"])
        print(("\n" + _BOLD + summary + _RESET) if use_color else "\n" + summary)

    return 1 if total["error"] or (args.strict and n) else 0


if __name__ == "__main__":
    sys.exit(main())
