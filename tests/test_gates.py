"""Exercise the generated gates through their supported local entry points."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1]
FAKE = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


class GateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="dev-kit-gates-test-")
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name) / "project"
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        generated = subprocess.run([KIT / "bin/dev-kit", "init", self.project, "--profile", "minimal"],
                                   cwd=KIT, text=True, capture_output=True, env=self.env)
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.run_ok("git", "init", "--quiet")
        self.run_ok("git", "config", "user.name", "Dev-kit tests")
        self.run_ok("git", "config", "user.email", "dev-kit-tests@example.invalid")

    def run_command(self, *args, data=None, env=None):
        return subprocess.run(args, cwd=self.project, text=True, capture_output=True, input=data,
                              env=env or self.env, timeout=100)

    def run_ok(self, *args, **kwargs):
        result = self.run_command(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def add(self, path, contents):
        file = self.project / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(contents)
        self.run_ok("git", "add", "--", path)

    def commit(self, message, *, fixture=False):
        prefix = ("-c", f"core.hooksPath={os.devnull}") if fixture else ()
        return self.run_command("git", *prefix, "commit", "--quiet", "-m", message)

    def hook(self, event, turn="turn-1", **fields):
        payload = {"hook_event_name": event, "session_id": "fixture-session", "turn_id": turn, **fields}
        response = self.run_ok("python3", "scripts/codex_hook.py", data=json.dumps(payload))
        return json.loads(response)

    def initial_commit(self):
        self.run_ok("git", "add", ".")
        self.assertEqual(self.commit("Fixture scaffold", fixture=True).returncode, 0)
        oid = self.run_ok("git", "rev-parse", "HEAD").strip()
        return oid

    def test_hooks_refuse_to_replace_an_existing_path(self):
        self.run_ok("git", "config", "core.hooksPath", "other-hooks")
        result = self.run_command("make", "hooks")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing core.hooksPath", result.stderr)
        self.assertEqual(self.run_ok("git", "config", "core.hooksPath").strip(), "other-hooks")

    @unittest.skipUnless(shutil.which("gitleaks"), "Gitleaks binary is required for real Git and prompt scanning")
    def test_precommit_rejects_secrets_and_paths_but_allows_safe_changes(self):
        self.run_ok("make", "hooks")
        (self.project / "Makefile").write_text("verify-staged:\n\t@true\n")
        self.run_ok("git", "add", ".")
        safe = self.commit("Scaffold")
        self.assertEqual(safe.returncode, 0, safe.stdout + safe.stderr)
        self.add("notes.py", f'fixture = "{FAKE}"\n')
        result = self.commit("Secret fixture")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Gitleaks detected", result.stderr)
        self.assertNotIn(FAKE, result.stdout + result.stderr)
        self.run_ok("git", "reset", "--quiet", "HEAD", "notes.py")
        (self.project / ".env").write_text("SYNTHETIC=placeholder\n")
        self.run_ok("git", "add", "--force", ".env")
        result = self.commit("Sensitive path fixture")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Protected paths", result.stderr)
        self.run_ok("git", "reset", "--quiet", "HEAD", ".env")
        (self.project / ".dev-kit/rollback.json").write_text("{}\n")
        self.run_ok("git", "add", "--force", ".dev-kit/rollback.json")
        result = self.commit("Private rollback fixture")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Protected paths", result.stderr)

    @unittest.skipUnless(shutil.which("gitleaks"), "Gitleaks binary is required for real outbound scanning")
    def test_prepush_scans_commits_removed_from_the_worktree(self):
        original = self.initial_commit()
        self.add("notes.py", f'fixture = "{FAKE}"\n')
        self.assertEqual(self.commit("Secret fixture", fixture=True).returncode, 0)
        self.run_ok("git", "rm", "notes.py")
        self.assertEqual(self.commit("Remove fixture", fixture=True).returncode, 0)
        tip = self.run_ok("git", "rev-parse", "HEAD").strip()
        data = f"refs/heads/local {tip} refs/heads/remote {original}\n"
        result = self.run_command(".githooks/pre-push", data=data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Gitleaks detected", result.stderr)
        self.assertNotIn(FAKE, result.stdout + result.stderr)

    def test_staged_checks_fail_when_required_scanner_is_missing(self):
        self.run_ok("git", "add", ".")
        available = self.project / "available-tools"
        available.mkdir()
        (available / "git").symlink_to(shutil.which("git"))
        result = self.run_command(sys.executable, "scripts/dev_checks.py", "verify-staged",
                                  env={**self.env, "PATH": str(available)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Required tool gitleaks is missing", result.stderr)

    @unittest.skipUnless(shutil.which("gitleaks") and shutil.which("semgrep"), "Real Gitleaks and Semgrep executables are required")
    def test_prepush_allows_a_safe_committed_tip(self):
        tip = self.initial_commit()
        (self.project / "README.md").write_text("Local uncommitted notes\n")
        data = f"refs/heads/local {tip} refs/heads/remote {'0' * len(tip)}\n"
        output = self.run_ok(".githooks/pre-push", data=data)
        self.assertIn("Semgrep reported no findings", output)
        self.assertEqual((self.project / "README.md").read_text(), "Local uncommitted notes\n")

    @unittest.skipUnless(shutil.which("semgrep"), "Semgrep binary is required for real static analysis")
    def test_semgrep_fails_on_a_known_insecure_pattern(self):
        self.initial_commit()
        self.run_ok("make", "static")
        self.add("shell_fixture.py", 'import subprocess\nsubprocess.run(["true"], shell=True)\n')
        result = self.run_command("make", "static")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("python-shell-true", result.stdout)
        self.assertNotIn('subprocess.run(["true"]', result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("gitleaks"), "Gitleaks binary is required for real prompt scanning")
    def test_codex_hook_blocks_a_secret_and_bounds_failed_verification(self):
        (self.project / "Makefile").write_text("verify:\n\t@true\n")
        self.initial_commit()
        self.env["DEV_KIT_AUDIT"] = "1"
        secret = self.hook("UserPromptSubmit", prompt=f"fixture {FAKE}")
        self.assertEqual(secret["decision"], "block")
        self.assertNotIn(FAKE, json.dumps(secret))
        self.assertEqual(self.hook("UserPromptSubmit", prompt="Explain the project."), {})
        (self.project / "README.md").write_text("Documentation only\n")
        self.assertEqual(self.hook("Stop", stop_hook_active=False), {})
        self.hook("UserPromptSubmit", "turn-2", prompt="Edit the script.")
        self.add("fixture.py", "print(1)  \n")
        first = self.hook("Stop", "turn-2", stop_hook_active=False)
        self.assertEqual(first["decision"], "block")
        self.hook("UserPromptSubmit", "turn-3", prompt=first["reason"])
        last = self.hook("Stop", "turn-3", stop_hook_active=True)
        self.assertIn("remains unresolved", last["systemMessage"])
        self.assertNotIn("decision", last)
        self.add("fixture.py", "print(1)\n")
        self.assertIn("verification passed", self.hook("Stop", "turn-3", stop_hook_active=True)["systemMessage"])
        records = (self.project / ".scratch/codex-hooks.jsonl").read_text()
        self.assertNotIn(FAKE, records)
        self.assertNotIn("fixture-session", records)
        self.assertNotIn("Explain the project", records)
        self.run_ok("git", "check-ignore", ".scratch/codex-hooks.jsonl", "artifacts/screenshot.png")


if __name__ == "__main__":
    unittest.main()
