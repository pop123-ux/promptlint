"""Project configuration (standard library only)."""

from dataclasses import dataclass, field
from pathlib import Path
import tomllib

DEFAULT_MAX_PROMPT_LENGTH = 200


@dataclass(frozen=True)
class Config:
    """Resolved rule settings; CLI options may override these defaults."""

    disable: frozenset[str] = field(default_factory=frozenset)
    max_prompt_length: int = DEFAULT_MAX_PROMPT_LENGTH

    def __post_init__(self):
        if type(self.max_prompt_length) is not int or self.max_prompt_length < 1:
            raise ValueError("max_prompt_length must be a positive integer")
        if isinstance(self.disable, str) or not all(
            isinstance(code, str) and code.strip() for code in self.disable
        ):
            raise ValueError("disable must contain non-empty rule-code strings")
        object.__setattr__(self, "disable",
                           frozenset(code.strip().upper() for code in self.disable))


def load_config(start=None):
    """Read the nearest pyproject.toml from the caller's directory upward."""
    directory = Path.cwd() if start is None else Path(start).resolve()
    for parent in (directory, *directory.parents):
        path = parent / "pyproject.toml"
        if not path.is_file():
            continue
        try:
            with path.open("rb") as stream:
                data = tomllib.load(stream)
            settings = data.get("tool", {}).get("promptlint", {})
            if not isinstance(settings, dict):
                raise ValueError("[tool.promptlint] must be a table")
            unknown = settings.keys() - {"disable", "max_prompt_length"}
            if unknown:
                raise ValueError("unknown keys: " + ", ".join(sorted(unknown)))
            disabled = settings.get("disable", [])
            if not isinstance(disabled, list):
                raise ValueError("disable must be an array of rule codes")
            return Config(disable=disabled,
                          max_prompt_length=settings.get("max_prompt_length",
                                                         DEFAULT_MAX_PROMPT_LENGTH))
        except (OSError, ValueError, AttributeError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    return Config()
