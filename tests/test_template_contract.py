import json
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TemplateContractTests(unittest.TestCase):
    def test_template_files_parse(self):
        for path in sorted((ROOT / "templates").rglob("*")):
            with self.subTest(path=path.relative_to(ROOT)):
                if path.suffix == ".json":
                    json.loads(path.read_bytes())
                elif path.suffix == ".toml" or path.name == "uv.lock":
                    tomllib.loads(path.read_text())
                elif path.suffix == ".py":
                    compile(path.read_bytes(), str(path), "exec")
                elif path.suffix == ".sh" or path.parent.name == ".githooks":
                    shell = "sh" if path.parent.name == ".githooks" else "bash"
                    subprocess.run([shell, "-n", path], check=True)

    def test_custom_skills_have_valid_metadata_and_instructions(self):
        for name in ("init-project", "ambitious-objective", "skill-evaluator"):
            with self.subTest(skill=name):
                text = (ROOT / "skills" / name / "SKILL.md").read_text()
                opening, metadata, body = text.split("---", 2)
                self.assertFalse(opening.strip())
                self.assertIn(f"\nname: {name}\n", metadata)
                self.assertRegex(metadata, r"\ndescription: .{20,}")
                self.assertGreater(len(body.splitlines()), 5)

    def test_local_artifact_anchors_are_versionable_kit_templates(self):
        for directory in (".scratch", "artifacts"):
            for filename in (".gitignore", ".gitkeep"):
                path = ROOT / "templates/base" / directory / filename
                with self.subTest(path=path.relative_to(ROOT)):
                    self.assertTrue(path.is_file())
                    ignored = subprocess.run(
                        ["git", "-c", "core.excludesFile=/dev/null", "check-ignore", "--no-index", "-q", path],
                        cwd=ROOT, check=False,
                    )
                    self.assertEqual(ignored.returncode, 1)

    def test_external_workflow_actions_are_pinned(self):
        for base in (ROOT, ROOT / "templates/base"):
            for path in (base / ".github/workflows").glob("*.yml"):
                with self.subTest(path=path.relative_to(ROOT)):
                    for action in re.findall(r"^\s*-?\s*uses:\s*(\S+)", path.read_text(), re.M):
                        self.assertRegex(action, r"^[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}$")
