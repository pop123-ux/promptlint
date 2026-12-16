"""promptlint — ESLint for your LLM prompts."""

__version__ = "0.1.0"

from .core import lint_text, Finding, Rule, RULES
from .config import Config, load_config

__all__ = ["lint_text", "Finding", "Rule", "RULES", "Config", "load_config", "__version__"]
