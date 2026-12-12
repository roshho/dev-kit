import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ProjectLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dev-kit-test-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.project = self.workspace / "project"

    def cli(self, *args, kit=ROOT, code=0):
        result = subprocess.run(
            [kit / "bin/dev-kit", *map(str, args)],
            cwd=self.workspace,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_each_profile_generates_only_relevant_layers(self):
        for profile in ("minimal", "backend", "frontend", "fullstack"):
            with self.subTest(profile=profile):
                project = self.workspace / profile
                self.cli("init", project, "--profile", profile)
                for relative in (
                    "README.md", "AGENTS.md", "ARCHITECTURE.md", "Makefile",
                    ".gitignore", ".dev-kit/manifest.json", ".vscode/tasks.json",
                    ".agents/skills/init-project/SKILL.md",
                ):
                    self.assertTrue((project / relative).is_file(), relative)
                self.assertEqual((project / "backend").exists(), profile in {"backend", "fullstack"})
                self.assertEqual((project / "frontend").exists(), profile in {"frontend", "fullstack"})
                self.assertEqual((project / "tests/e2e").exists(), profile == "fullstack")
                self.assertFalse((project / "compose.yaml").exists())
                self.assertEqual(self.manifest(project)["profile"], profile)

    def test_preview_existing_repository_and_idempotency(self):
        self.project.mkdir()
        subprocess.run(["git", "init", "-q", self.project], check=True)
        readme = self.project / "README.md"
        readme.write_text("User's README\n")
        snapshot = sorted(str(p.relative_to(self.project)) for p in self.project.rglob("*"))
        self.assertIn("preserve README.md", self.cli("init", self.project, "--preview"))
        self.assertEqual(snapshot, sorted(str(p.relative_to(self.project)) for p in self.project.rglob("*")))
        absent = self.workspace / "absent"
        self.cli("init", absent, "--dry-run")
        self.assertFalse(absent.exists())
        self.assertIn("preserve README.md", self.cli("init", self.project))
        self.assertIn("No files to write", self.cli("init", self.project))
        self.assertEqual(readme.read_text(), "User's README\n")
        self.assertNotIn("README.md", self.manifest()["files"])

    def test_git_ignores_local_artifacts_and_keeps_manifest(self):
        self.cli("init", self.project)
        subprocess.run(["git", "init", "-q", self.project], check=True)
        for path in (".env", ".scratch/note.md", "artifacts/report.json", ".dev-kit/rollback.json", "x.pem"):
            ignored = subprocess.run(["git", "-C", self.project, "check-ignore", "-q", path], check=False)
            self.assertEqual(ignored.returncode, 0, path)
        visible = subprocess.run(["git", "-C", self.project, "check-ignore", "-q", ".dev-kit/manifest.json"], check=False)
        self.assertEqual(visible.returncode, 1)

    def test_existing_ignore_and_makefile_collisions_are_reported(self):
        self.project.mkdir()
        subprocess.run(["git", "init", "-q", self.project], check=True)
        (self.project / ".gitignore").write_text("vendor/\n")
        (self.project / "Makefile").write_text("verify:; @true\n")
        self.assertIn("Local paths still exposed to Git", self.cli("init", self.project))
        for name in (".scratch/note.md", "artifacts/note.json"):
            self.assertEqual(subprocess.run(
                ["git", "-C", self.project, "check-ignore", "-q", name], check=False,
            ).returncode, 0)
        self.assertIn("Add private local paths", self.cli("check", self.project, code=1))
        (self.project / ".gitignore").write_text((ROOT / "templates/base/.gitignore").read_text())
        self.assertIn("==> verify", self.cli("check", self.project))
        self.assertEqual((self.project / "Makefile").read_text(), "verify:; @true\n")

    def test_interrupted_transaction_recovery_preserves_unrelated_edits(self):
        self.cli("init", self.project)
        readme = self.project / "README.md"
        before = readme.read_bytes()
        after = b"Planned content\n"
        def pack(data):
            return {"data": base64.b64encode(data).decode(), "mode": 0o644}

        pending = self.project / ".dev-kit/pending.json"
        pending.write_text(json.dumps({"README.md": [pack(before), pack(after)]}))
        readme.write_bytes(after)
        self.assertIn("restore README.md", self.cli("update", self.project, "--recover", "--preview"))
        self.assertEqual(readme.read_bytes(), after)
        readme.write_text("User edit\n")
        self.cli("update", self.project, "--recover", code=1)
        self.assertEqual(readme.read_text(), "User edit\n")
        readme.write_bytes(after)
        self.cli("update", self.project, "--recover")
        self.assertEqual(readme.read_bytes(), before)
        self.assertFalse(pending.exists())

    def test_verification_skill_update_preserves_customization(self):
        self.cli("init", self.project, "--profile", "fullstack")
        skill = self.project / ".agents/skills/verify-app/SKILL.md"
        self.assertIn("name: verify-app", self.cli("verification", self.project))
        self.assertFalse(skill.exists())
        self.cli("verification", self.project, "--write")
        self.assertIn("make test-e2e", skill.read_text())
        skill.write_text("Personal verification recipe\n")
        self.cli("verification", self.project, "--write", code=1)
        self.assertEqual(skill.read_text(), "Personal verification recipe\n")

    def test_symlink_to_other_project_is_never_followed(self):
        self.project.mkdir()
        outside = self.workspace / "outside"
        outside.mkdir()
        (self.project / ".vscode").symlink_to(outside, target_is_directory=True)
        self.cli("init", self.project, code=1)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.project / "README.md").exists())

    def test_updates_and_rollback_preserve_edits(self):
        self.cli("init", self.project)
        candidate = self.release()
        managed = self.project / "AGENTS.md"
        original = managed.read_text()
        template = candidate / "templates/base/AGENTS.md"
        template.write_text(original + "\nRelease change.\n")
        (candidate / "templates/base/new.txt").write_text("New file\n")

        managed.write_text("Custom agent instructions\n")
        self.assertIn("AGENTS.md", self.cli("update", self.project, kit=candidate, code=1))
        self.assertEqual(managed.read_text(), "Custom agent instructions\n")
        self.assertFalse((self.project / "new.txt").exists())

        managed.write_text(original)
        self.assertIn("replace AGENTS.md", self.cli("update", self.project, "--dry-run", kit=candidate))
        self.assertEqual(managed.read_text(), original)
        self.cli("update", self.project, kit=candidate)
        self.assertEqual(self.manifest()["version"], "1.1.0")
        self.assertIn("Release change.", managed.read_text())

        (self.project / "new.txt").write_text("Edited after update\n")
        self.cli("update", self.project, "--rollback", kit=candidate, code=1)
        self.assertEqual(self.manifest()["version"], "1.1.0")
        (self.project / "new.txt").write_text("New file\n")
        self.cli("update", self.project, "--rollback", kit=candidate)
        self.assertEqual(managed.read_text(), original)
        self.assertFalse((self.project / "new.txt").exists())
        self.assertEqual(self.manifest()["version"], "1.0.0")

    def test_docker_and_database_are_explicit(self):
        self.cli("init", self.project, "--profile", "fullstack", "--database", "postgres", code=1)
        self.cli("init", self.project, "--profile", "fullstack", "--docker", "--database", "postgres")
        for name in ("compose.yaml", "compose.postgres.yaml", "backend/Dockerfile", "frontend/Dockerfile"):
            self.assertTrue((self.project / name).is_file(), name)
        self.assertTrue(self.manifest()["docker"])
        self.assertEqual(self.manifest()["database"], "postgres")

    def release(self):
        release = self.workspace / "kit"
        for name in ("bin", "src", "skills", "templates"):
            shutil.copytree(ROOT / name, release / name, ignore=shutil.ignore_patterns("__pycache__"))
        (release / "VERSION").write_text("1.1.0\n")
        return release

    def manifest(self, project=None):
        return json.loads(((project or self.project) / ".dev-kit/manifest.json").read_text())


if __name__ == "__main__":
    unittest.main()
