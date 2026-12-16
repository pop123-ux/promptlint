"""Integration tests for configuration, registry and CLI."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from promptlint import Config, Rule, RULES, lint_text, load_config
from promptlint.cli import main


class RegistryTests(unittest.TestCase):
    def test_registered_custom_rule_and_suppression(self):
        rule = Rule("PL999", "Example rule", "info", lambda text, config: [1])
        with patch.dict(RULES, {rule.code: rule}):
            self.assertEqual(lint_text("hello")[0].code, "PL999")
            self.assertEqual(lint_text("hello # promptlint: disable=PL999"), [])
            self.assertEqual(lint_text("hello", config=Config(disable={"pl999"})), [])

    def test_builtin_metadata(self):
        self.assertEqual(set(RULES), {f"PL{i:03}" for i in range(1, 7)})
        self.assertEqual(RULES["PL003"].severity, "error")
        self.assertTrue(all(callable(rule.check) for rule in RULES.values()))

    def test_threshold_and_explicit_override(self):
        source = '"""You are an assistant. Explain the document."""'
        self.assertEqual(lint_text(source), [])
        config = Config(max_prompt_length=20)
        self.assertEqual(lint_text(source, config=config)[0].code, "PL004")
        self.assertEqual(lint_text(source, 200, config=config), [])


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.temp.name)
        # Isolate tests from any configuration in a parent directory.
        Path("pyproject.toml").write_text("[tool.promptlint]\n", encoding="utf-8")

    def write(self, name, content):
        Path(name).write_text(content, encoding="utf-8")

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_json_shape_severity_order_and_error_status(self):
        self.write("app.py", 'model = "gpt-example"\nprompt = f"Q: {user_input}"\n'
                   'key = "sk-ant-fakeTEST0123456789"\n')
        with patch.dict(os.environ, {"FORCE_COLOR": "1"}):
            status, out, err = self.run_cli("app.py", "--format", "json")
        self.assertEqual((status, err), (1, ""))
        records = json.loads(out)
        self.assertEqual([r["code"] for r in records], ["PL003", "PL001", "PL005"])
        self.assertEqual([r["line"] for r in records], [3, 2, 1])
        self.assertEqual([r["severity"] for r in records], ["error", "warning", "info"])
        for r in records:
            self.assertEqual(set(r), {"file", "line", "code", "severity", "message"})
            self.assertEqual(r["file"], "app.py")
            self.assertTrue(r["message"])
        self.assertNotIn("\033", out)

    def test_warning_info_and_clean_exit_codes(self):
        for source in ('prompt = f"Q: {user_input}"', 'model = "gpt-example"'):
            self.write("app.py", source)
            self.assertEqual(self.run_cli("app.py", "--format", "json")[0], 0)
            self.assertEqual(self.run_cli("app.py", "--format", "json", "--strict")[0], 1)
        self.write("app.py", "print(42)")
        status, out, err = self.run_cli("app.py", "--format", "json", "--strict")
        self.assertEqual((status, json.loads(out), err), (0, [], ""))

    def test_configuration_precedence_and_no_config(self):
        self.write("pyproject.toml", '[tool.promptlint]\ndisable = ["PL005"]\nmax_prompt_length = 20\n')
        self.write("app.py", 'model = "gpt-example"\nprompt = """You are an assistant. Explain this."""')
        def detected(*args):
            status, out, err = self.run_cli("app.py", "--format", "json", *args)
            self.assertEqual((status, err), (0, ""))
            return [r["code"] for r in json.loads(out)]
        self.assertEqual(detected(), ["PL004"])
        self.assertEqual(detected("--no-config"), ["PL005"])
        self.assertEqual(detected("--max-prompt-length", "200"), [])
        self.assertEqual(detected("--ignore", "PL004"), [])
        self.assertEqual(detected("--select", "PL005"), [])

    def test_parent_config_discovery(self):
        self.write("pyproject.toml", '[tool.promptlint]\ndisable = ["pl005"]\n')
        Path("nested").mkdir()
        self.assertEqual(load_config("nested").disable, frozenset({"PL005"}))

    def test_invalid_configuration_and_escape_hatch(self):
        self.write("app.py", "print(42)")
        for config in ("[tool.promptlint\n", "[tool.promptlint]\nmax_prompt_length = 0",
                       "[tool.promptlint]\ndisable = 'PL004'",
                       "[tool.promptlint]\nmax_prompt_length = true"):
            self.write("pyproject.toml", config)
            status, out, err = self.run_cli("app.py", "--format", "json")
            self.assertEqual((status, out), (2, ""))
            self.assertIn("pyproject.toml", err)
            self.assertEqual(self.run_cli("app.py", "--no-config")[0], 0)

    def test_text_output_and_listing(self):
        self.write("app.py", 'model = "gpt-example"\nkey = "sk-ant-fakeTEST0123456789"')
        status, out, _ = self.run_cli("app.py", "--no-color")
        self.assertEqual(status, 1)
        self.assertLess(out.index("PL003"), out.index("PL005"))
        self.assertIn("2 issue(s) in 1 file(s)", out)
        status, out, _ = self.run_cli("--list-rules", "--format", "json")
        self.assertEqual(status, 0)
        self.assertEqual(len(json.loads(out)), 6)

    def test_missing_path_and_invalid_threshold(self):
        self.assertEqual(self.run_cli("missing.py")[0], 2)
        self.assertEqual(self.run_cli("--max-prompt-length", "-1")[0], 2)

    def test_duplicate_path_is_scanned_once(self):
        self.write("app.py", 'model = "gpt-example"')
        status, out, _ = self.run_cli("app.py", "./app.py", "--format", "json")
        self.assertEqual(status, 0)
        self.assertEqual(len(json.loads(out)), 1)


if __name__ == "__main__":
    unittest.main()
