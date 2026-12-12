"""Command-line interface for the reusable development kit."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from . import project


def directory(value: str) -> Path:
    return Path(value).expanduser().resolve()


def init(args: argparse.Namespace) -> None:
    project.init(args.directory, args.profile, args.docker, args.database, args.preview)
    if not args.preview:
        gaps = missing_ignores(args.directory)
        if gaps:
            print("Review the preserved .gitignore. Local paths still exposed to Git: " + ", ".join(gaps),
                  file=sys.stderr)


LOCAL_PATHS = (
    ".env", ".env.local", ".scratch/notes.jsonl", "artifacts/session.json",
    ".dev-kit/pending.json", ".dev-kit/rollback.json", "local.pem",
)


def missing_ignores(root: Path) -> list[str]:
    if not root.is_dir() or not shutil.which("git"):
        return []
    in_git = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root,
                            capture_output=True, check=False)
    if in_git.returncode or in_git.stdout.strip() != b"true":
        return []
    ignored = subprocess.run(["git", "check-ignore", "--no-index", "-z", "--stdin"],
                             input=b"\0".join(path.encode() for path in LOCAL_PATHS) + b"\0",
                             cwd=root, capture_output=True, check=False)
    if ignored.returncode not in (0, 1):
        raise ValueError("Git could not verify local ignore rules.")
    return [path for path in LOCAL_PATHS if path.encode() not in ignored.stdout.split(b"\0")]


def update(args: argparse.Namespace) -> None:
    if not (args.preview or args.recover or args.rollback):
        gaps = missing_ignores(args.directory)
        if gaps:
            raise ValueError("Update requires private local paths in .gitignore: " + ", ".join(gaps))
    project.update(args.directory, preview=args.preview, rollback=args.rollback, recover=args.recover)


TOOLS = {
    "git": "Install Git with Homebrew or your Linux package manager.",
    "make": "Install Xcode Command Line Tools or GNU Make from your Linux package manager.",
    "gitleaks": "Install Gitleaks from its official release or run brew install gitleaks.",
    "semgrep": "Run uv tool install --python 3.12 semgrep or install it from semgrep.dev.",
    "uv": "Run brew install uv or follow docs.astral.sh/uv/getting-started/installation/.",
    "node": "Install Node.js 24 LTS with nvm or from nodejs.org.",
    "npm": "Install Node.js 24 LTS with npm included.",
    "docker": "Install Docker Desktop or Docker Engine with the Compose plugin.",
    "trivy": "Install Trivy from its official release or run brew install trivy.",
    "codex": "Install the Codex CLI from OpenAI.",
    "agent-browser": "Install the optional agent-browser CLI from Vercel.",
    "code": "In VS Code, run Shell Command: Install 'code' command in PATH.",
    "t3": "Install the optional T3 Code desktop app or CLI from t3.codes.",
}


def doctor(args: argparse.Namespace) -> int:
    installed = project.installation(args.directory)
    config = (
        project.Project(args.profile, bool(args.docker), "none")
        if args.profile
        else installed[0] if installed else project.Project("minimal", bool(args.docker), "none")
    )
    required = {"git", "make", "gitleaks", "semgrep"}
    if config.profile in ("fullstack", "backend"):
        required.add("uv")
    if config.profile in ("fullstack", "frontend"):
        required.update(("node", "npm"))
    if config.docker or args.docker:
        required.update(("docker", "trivy"))
    optional = {"codex", "agent-browser", "code", "t3"}
    print(f"Python {sys.version.split()[0]} ({sys.executable})")
    missing = False
    for tool in sorted(required | optional):
        path = shutil.which(tool)
        if path:
            print(f"available {tool}: {path}")
        else:
            print(f"{'required' if tool in required else 'optional'} {tool}: {TOOLS[tool]}")
            missing |= tool in required
    for name, expected in (("node", "24"), ("npm", "11")):
        if name in required and shutil.which(name):
            version = subprocess.run([name, "--version"], capture_output=True, text=True, check=False)
            major = version.stdout.strip().removeprefix("v").partition(".")[0]
            if version.returncode or major != expected:
                print(f"required {name} major {expected}: {TOOLS[name]}")
                missing = True
    if "uv" in required and shutil.which("uv"):
        audit = subprocess.run(["uv", "audit", "--help"], capture_output=True, check=False)
        if audit.returncode:
            print(f"required uv with audit support: {TOOLS['uv']}")
            missing = True
    if "docker" in required and shutil.which("docker"):
        compose = subprocess.run(["docker", "compose", "version"], capture_output=True, check=False)
        if compose.returncode:
            print(f"required Docker Compose: {TOOLS['docker']}")
            missing = True
        daemon = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                                capture_output=True, check=False, timeout=10)
        if daemon.returncode:
            print("required Docker daemon: Start Docker and check access to the configured Docker socket.")
            missing = True
    return int(missing)


def check(args: argparse.Namespace) -> int:
    installed = project.installation(args.directory)
    if installed is None:
        raise ValueError("This directory has no dev-kit manifest. Run dev-kit init or select the project root.")
    if project.read(args.directory, project.PENDING):
        raise ValueError("Recover the incomplete project operation before verification.")
    gaps = missing_ignores(args.directory)
    if gaps:
        raise ValueError("Add private local paths to .gitignore before verification: " + ", ".join(gaps))
    gate = "scripts/dev_checks.py"
    current = project.read(args.directory, gate)
    if current is None or installed[2].get(gate) != current.signature:
        raise ValueError("The generated verification script is missing, modified, or was preserved during init. "
                         "Review that script and invoke the project's verification manually.")
    return subprocess.run(
        [sys.executable, gate, "submission" if args.full else "verify"], cwd=args.directory, check=False
    ).returncode


def main() -> int:
    parser = argparse.ArgumentParser(prog="dev-kit", description="Generate and verify reusable development projects.")
    parser.add_argument("--version", action="version", version=project.version())
    commands = parser.add_subparsers(dest="command", required=True)

    initialize = commands.add_parser("init", help="Generate a project from local templates.")
    initialize.add_argument("directory", type=directory, nargs="?", default=".")
    initialize.add_argument("--profile", choices=project.PROFILES, help="Defaults to minimal for new projects.")
    initialize.add_argument("--docker", action="store_true", default=None, help="Add container assets.")
    initialize.add_argument("--database", choices=("none", "postgres"), help="PostgreSQL requires Docker and a backend.")
    initialize.add_argument("--dry-run", "--preview", dest="preview", action="store_true")
    initialize.set_defaults(run=init)

    diagnose = commands.add_parser("doctor", help="Check the tools needed for a project profile.")
    diagnose.add_argument("directory", type=directory, nargs="?", default=".")
    diagnose.add_argument("--profile", choices=project.PROFILES)
    diagnose.add_argument("--docker", action="store_true")
    diagnose.set_defaults(run=doctor)

    verify = commands.add_parser("check", help="Run the generated project verification entry point.")
    verify.add_argument("directory", type=directory, nargs="?", default=".")
    verify.add_argument("--full", action="store_true", help="Run the full submission gate.")
    verify.set_defaults(run=check)

    upgrade = commands.add_parser("update", help="Apply a newer template release or roll back the last local upgrade.")
    upgrade.add_argument("directory", type=directory, nargs="?", default=".")
    upgrade.add_argument("--dry-run", "--preview", dest="preview", action="store_true")
    mode = upgrade.add_mutually_exclusive_group()
    mode.add_argument("--rollback", action="store_true")
    mode.add_argument("--recover", action="store_true", help="Restore an interrupted operation.")
    upgrade.set_defaults(run=update)

    from . import audit, evaluation, integrations, verification

    for module in (integrations, verification, evaluation, audit):
        module.register(commands)
    args = parser.parse_args()
    try:
        return args.run(args) or 0
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"dev-kit: {error}", file=sys.stderr)
        return 1
