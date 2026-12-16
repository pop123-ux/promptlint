"""Core linting engine for promptlint.

Pure-stdlib, language-agnostic heuristics that scan source/text files for
common LLM-prompt anti-patterns. Each rule is intentionally high-signal:
the goal is to flag the mistakes that actually ship, not to nag.
"""

import re
from collections import namedtuple
from dataclasses import dataclass, replace
from typing import Callable, Iterable

from .config import Config, DEFAULT_MAX_PROMPT_LENGTH

Finding = namedtuple("Finding", "line col code severity message")

_PROMPT_KW = re.compile(
    r"(?i)\b(system_prompt|system|user_prompt|prompt|instructions?|messages|content|template|query)\b"
)
_MODEL_LITERAL = re.compile(
    r"""(?ix)
    \bmodel\b \s* [:=] \s* ["']
    (gpt-|gpt4|o1|o3|o4-|claude-|claude_|gemini-|gemini_|llama|mistral|mixtral|deepseek|qwen|grok)
    """
)
# Known secret token shapes (high-signal, prefix-anchored to avoid false positives).
_SECRET = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_\-]{20,}"
    r"|gsk_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,})"
)
_SECRET_CTX = re.compile(r"(?i)(api[_-]?key|secret|token|authorization|bearer)")

# An f-string prefix on the line (template/JS backtick handled separately by concat rule).
_FSTRING = re.compile(r"(?<![\w])[fF][\"']")
# Untrusted input interpolated INSIDE an f-string brace, e.g. f"...{user_input}..."
_INTERP_UNTRUSTED = re.compile(
    r"\{[^{}]*(?:user_?input|request\b|req\.|sys\.argv|argv|params\b|event\[|input\s*\(|\.body|get_json)[^{}]*\}",
    re.I,
)
# Untrusted input glued on with string concatenation.
_CONCAT_UNTRUSTED = re.compile(
    r"""(?ix)
    (?: ["']\s*\+\s* | \+\s* ) (?:user_?input|request\b|req\.|argv|params\b|event\[|input\s*\()
    | (?:user_?input|request\.\w+|params\[[^\]]*\]|argv\[[^\]]*\]) \s* \+
    """
)

_LLM_CALL = re.compile(
    r"(?i)(chat\.completions\.create|messages\.create|responses\.create"
    r"|\.generate_content|\.create_message|completions\.create|\.complete\s*\()"
)
_MAX_TOKENS = re.compile(
    r"(?i)max[_]?(tokens|output_tokens)|maxoutputtokens|max_tokens_to_sample"
)
_MESSAGES_ARRAY = re.compile(r"(?i)messages\s*[:=]\s*\[")
_ROLE_USER = re.compile(r"""(?i)["']role["']\s*:\s*["']user["']""")
_ROLE_SYSTEM = re.compile(r"""(?i)["']role["']\s*:\s*["']system["']""")

_TRIPLE_STRING = re.compile(r'"""(.*?)"""|\'\'\'(.*?)\'\'\'', re.DOTALL)
_PROMPTY_WORDS = re.compile(
    r"(?i)\b(you are|act as|your task|system prompt|summar|extract|classif|translate"
    r"|rewrite|generate|answer|respond|explain|analy[sz]|write a|list the)\b"
)
_FORMAT_KW = re.compile(
    r"(?i)(\b(json|yaml|xml|markdown|format|schema|bullet points?|table|csv)\b"
    r"|step[\s-]by[\s-]step|return only|respond with|reply with|output (a|the|only)"
    r"|in the form|```|^\s*[-*]\s|\d\.\s)"
)

_DISABLE = re.compile(r"promptlint:\s*disable(?:=([A-Z0-9,\s]+))?", re.I)


def _line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def _is_disabled(line_text, code):
    m = _DISABLE.search(line_text)
    if not m:
        return False
    if m.group(1) is None:  # bare "disable" turns off everything on the line
        return True
    return code.upper() in {c.strip().upper() for c in m.group(1).split(",")}


@dataclass(frozen=True)
class Rule:
    """A rule's metadata and detector, which yields one-based line numbers."""

    code: str
    description: str
    severity: str
    check: Callable[[str, Config], Iterable[int]]

    def __post_init__(self):
        if self.severity not in {"error", "warning", "info"}:
            raise ValueError(f"Unknown severity: {self.severity}")


def _check_untrusted(text, config):
    for i, line in enumerate(text.splitlines(), 1):
        if _PROMPT_KW.search(line) and (
            (_FSTRING.search(line) and _INTERP_UNTRUSTED.search(line))
            or _CONCAT_UNTRUSTED.search(line)
        ):
            yield i


def _check_token_limit(text, config):
    for match in _LLM_CALL.finditer(text):
        if not _MAX_TOKENS.search(text[match.start():match.start() + 600]):
            yield _line_of(text, match.start())


def _check_secret(text, config):
    for i, line in enumerate(text.splitlines(), 1):
        if _SECRET.search(line):
            yield i


def _check_long_prompt(text, config):
    for match in _TRIPLE_STRING.finditer(text):
        s = match.group(1) if match.group(1) is not None else match.group(2)
        if (s and len(s) >= config.max_prompt_length
                and _PROMPTY_WORDS.search(s) and not _FORMAT_KW.search(s)):
            yield _line_of(text, match.start())


def _check_model(text, config):
    for i, line in enumerate(text.splitlines(), 1):
        if _MODEL_LITERAL.search(line):
            yield i


def _check_system_role(text, config):
    for match in _MESSAGES_ARRAY.finditer(text):
        window = text[match.start():match.start() + 800]
        if _ROLE_USER.search(window) and not _ROLE_SYSTEM.search(window):
            yield _line_of(text, match.start())


RULES = {
    rule.code: rule for rule in (
        Rule("PL001",
             "Untrusted input is interpolated into a prompt — delimit or validate it "
             "to reduce prompt-injection risk.", "warning", _check_untrusted),
        Rule("PL002",
             "LLM call has no token limit (max_tokens) — set one to cap cost and "
             "runaway output.", "warning", _check_token_limit),
        Rule("PL003",
             "Hardcoded API key/secret — move it to an environment variable.",
             "error", _check_secret),
        Rule("PL004",
             "Long prompt has no output-format instruction — tell the model the "
             "expected format (JSON/schema/structure).", "warning", _check_long_prompt),
        Rule("PL005",
             "Hardcoded model id — centralize it in config so models are easy to swap.",
             "info", _check_model),
        Rule("PL006",
             "messages[] has a user role but no system role — add a system message "
             "to anchor behavior.", "info", _check_system_role),
    )
}


def lint_text(text, max_prompt_length=None, *, config=None):
    """Return findings sorted by line/code; explicit threshold overrides config."""
    config = Config() if config is None else config
    if max_prompt_length is not None:
        config = replace(config, max_prompt_length=max_prompt_length)
    lines = text.splitlines()
    findings = []
    for rule in RULES.values():
        if rule.code in config.disable:
            continue
        for line in rule.check(text, config):
            if 1 <= line <= len(lines) and not _is_disabled(lines[line - 1], rule.code):
                findings.append(Finding(line, 1, rule.code, rule.severity,
                                        rule.description))
    return sorted(findings, key=lambda f: (f.line, f.code))
