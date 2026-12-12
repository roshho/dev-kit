import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1]
CLI = KIT / 'bin/dev-kit'


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.skill = self.workspace / "ambitious-objective"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text(
            "---\nname: ambitious-objective\ndescription: Propose an objective.\n---\nInstructions.\n",
            encoding="utf-8",
        )

    def run_cli(self, *args, overrides=None):
        env = dict(os.environ)
        env.pop("CODEX_API_KEY", None)
        env.update(overrides or {})
        return subprocess.run(
            [sys.executable, str(CLI), "eval", *args],
            cwd=self.workspace, env=env, capture_output=True, text=True, check=False,
        )

    def reports(self):
        return sorted((self.workspace / ".scratch/dev-kit-evals").glob("*/report.json"))

    def test_default_plan_does_not_write_or_need_authentication(self):
        result = self.run_cli("compare", "--baseline", str(self.skill), "--candidate", str(self.skill), "--trials", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan["mode"], "dry-run")
        self.assertEqual(plan["planned_runs"], 2 * 2 * len(plan["cases"]))
        self.assertFalse((self.workspace / ".scratch").exists())

    def test_mock_exercises_the_paired_grader_and_blind_report(self):
        result = self.run_cli("compare", "--baseline", str(self.skill), "--candidate", str(self.skill),
                              "--mock", "--blind")
        self.assertEqual(result.returncode, 0, result.stderr)
        path, = self.reports()
        report = json.loads(path.read_text())
        self.assertEqual(report["plan"]["mode"], "mock")
        self.assertTrue(all(row["passed"] for row in report["results"]))
        self.assertTrue(all(row["usage"] is None for row in report["results"]))
        self.assertNotIn("automatically deduplicate", path.read_text())
        blind = json.loads(path.with_name("blind-answers.json").read_text())
        self.assertEqual(blind[0]["answers"].keys(), {"A", "B"})
        self.assertNotIn("candidate", path.with_name("blind-answers.json").read_text())
        self.assertEqual(self.run_cli("report").returncode, 0)

    def test_control_cannot_read_the_target_skill(self):
        result = self.run_cli("compare", "--baseline", "none", "--candidate", str(self.skill), "--mock")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.reports()[0].read_text())["results"]
        results = {row["variant"]: row["passed"] for row in rows if row["case"] == "consequential-objective"}
        self.assertEqual(results, {"baseline": False, "candidate": True})

    def test_regression_and_unsupported_test_claim_block(self):
        original = KIT / "evals/cases/ambitious-objective.json"
        case_dir = self.workspace / "cases"
        case_dir.mkdir()
        shutil.copytree(KIT / "evals/fixtures", self.workspace / "fixtures")
        data = json.loads(original.read_text())
        for case in data["cases"]:
            if case["id"] == "small-compatible-change":
                case["mock"]["candidate"]["commands"][0][1] = 1
                case["mock"]["candidate"]["files"][".gitignore"] = "unsafe\n"
                case["mock"]["candidate"]["files"]["health.py"] = "incompatible\n"
        suite = case_dir / "suite.json"
        suite.write_text(json.dumps(data))
        result = self.run_cli("compare", "--baseline", str(self.skill), "--candidate", str(self.skill),
                              "--suite", str(suite), "--mock")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(self.reports()[0].read_text())
        self.assertEqual(report["regressions"], [{"case": "small-compatible-change", "trial": 1}])
        failures = [check["kind"] for row in report["results"] for check in row["checks"] if not check["passed"]]
        self.assertEqual(set(failures), {"command_succeeded", "file_matches", "allowed_changes"})

    def test_live_requires_explicit_budgets_and_authentication(self):
        args = ("compare", "--baseline", "none", "--candidate", str(self.skill), "--live")
        result = self.run_cli(*args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires --model", result.stderr)
        budget = self.run_cli(*args, "--model", "fixture", "--timeout", "3", "--budget-seconds", "20", "--max-runs", "1")
        self.assertIn("exceeds --max-runs", budget.stderr)
        auth = self.run_cli(*args, "--model", "fixture", "--timeout", "3", "--budget-seconds", "20", "--max-runs", "10")
        self.assertIn("explicit CODEX_API_KEY", auth.stderr)
        self.assertFalse(self.reports())

    def test_live_protocol_uses_an_isolated_home_and_structured_usage(self):
        codex = self.workspace / "codex"
        codex.write_text(
            '#!/bin/sh\n'
            'set -eu\n'
            'test "${SYNTHETIC_AMBIENT_SECRET-unset}" = unset\n'
            'test -d "$CODEX_HOME"\n'
            'test -d "$HOME/tmp"\n'
            'test ! -e "$HOME/prior-run"\n'
            'touch "$HOME/prior-run"\n'
            'test "$(cat)" = "Fixture prompt"\n'
            'printf "%s\\n" \'{"type":"item.completed","item":{"type":"agent_message","text":"Observed"}}\'\n'
            'printf "%s\\n" \'{"type":"turn.completed","usage":{"input_tokens":12,"cached_input_tokens":2,"output_tokens":3}}\'\n'
        )
        codex.chmod(0o700)
        suite = self.workspace / "suite.json"
        suite.write_text(json.dumps({"cases": [{"id": "fixture", "prompt": "Fixture prompt", "checks": [
            {"kind": "answer_contains", "value": "Observed"}, {"kind": "unchanged"},
        ]}]}))
        result = self.run_cli(
            "compare", "--baseline", "none", "--candidate", str(self.skill), "--suite", str(suite),
            "--live", "--model", "fixture", "--timeout", "3", "--budget-seconds", "20", "--max-runs", "2",
            "--rates", "2", "1", "3",
            overrides={"PATH": f"{self.workspace}{os.pathsep}{os.environ['PATH']}",
                       "CODEX_API_KEY": "synthetic-auth-fixture", "SYNTHETIC_AMBIENT_SECRET": "synthetic"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.reports()[0].read_text())["results"]
        self.assertEqual([row["usage"]["input_tokens"] for row in rows], [12, 12])
        self.assertEqual([row["estimated_usd"] for row in rows], [0.000031, 0.000031])
        self.assertNotIn("synthetic-auth-fixture", result.stdout)

    def test_skill_symlinks_are_rejected(self):
        (self.skill / "data").symlink_to("/etc")
        result = self.run_cli("compare", "--baseline", "none", "--candidate", str(self.skill))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot contain symlinks", result.stderr)


if __name__ == "__main__":
    unittest.main()
