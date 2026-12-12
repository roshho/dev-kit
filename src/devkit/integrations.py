"""Review and sync explicitly approved, pinned upstream skill files."""

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from . import project


@dataclass(frozen=True)
class Upstream:
    repo: str
    revision: str
    roots: tuple[str, ...]
    license: str | None


UPSTREAMS = {
    "matt": Upstream(
        "mattpocock/skills", "8497ce434abe59d36dc159ef47d46b4f84912c4f",
        ("skills/engineering", "skills/productivity"), "LICENSE",
    ),
    "pstack": Upstream(
        "cursor/plugins", "c6a1d764ee9eb0308ee099e17c04e566c76128b9",
        ("pstack/skills",), "pstack/LICENSE",
    ),
    "agent-browser": Upstream(
        "vercel-labs/agent-browser", "8e9f220d597179f9176e1b0c99f569fd2ef40f8e",
        ("skills",), "LICENSE",
    ),
    "openai": Upstream(
        "openai/skills", "49f948faa9258a0c61caceaf225e179651397431",
        ("skills/.curated", "skills/.system", "skills/.experimental"), None,
    ),
}


def catalog(_args) -> None:
    for name, upstream in UPSTREAMS.items():
        print(f"{name}: https://github.com/{upstream.repo} @ {upstream.revision}")
    print("Optional project skills. Prefer an existing official plugin or system skill when available.")


def source_files(upstream: Upstream, revision: str, name: str) -> tuple[str, dict[str, project.File]]:
    # Fetch Git objects without checking out files, reading repository configs,
    # initializing submodules, or executing upstream hooks.
    with tempfile.TemporaryDirectory(prefix="dev-kit-upstream-") as temp:
        environment = {
            "PATH": os.environ.get("PATH", os.defpath),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }

        def git(*arguments: str) -> bytes:
            result = subprocess.run(
                ["git", "--git-dir", temp, *arguments],
                cwd=temp, env=environment, capture_output=True, check=False, timeout=90,
            )
            if result.returncode:
                raise ValueError(f"Git {arguments[0]} failed for {upstream.repo}: "
                                 f"{result.stderr.decode(errors='replace').strip()}")
            return result.stdout

        git("init", "--bare", "--quiet")
        git("fetch", "--quiet", "--no-tags", "--depth=1", f"https://github.com/{upstream.repo}.git", revision)
        if git("rev-parse", "FETCH_HEAD").decode().strip() != revision:
            raise ValueError("Fetched revision differs from the requested commit.")
        paths = tuple(f"{prefix}/{name}" for prefix in upstream.roots)
        license_paths = (upstream.license,) if upstream.license else ()
        tree = git("ls-tree", "-r", "-z", revision, "--", *paths, *license_paths)
        exact_root = None
        entries = {}
        for entry in tree.split(b"\x00"):
            if not entry:
                continue
            metadata, path = entry.decode().split("\t", 1)
            mode, kind, sha = metadata.split()
            entries[path] = (mode, kind, sha)
            if path.endswith("/SKILL.md") and path.removesuffix("/SKILL.md") in paths:
                if exact_root is not None:
                    raise ValueError("Skill name appears in more than one source directory.")
                exact_root = path.removesuffix("/SKILL.md")
        if exact_root is None:
            raise ValueError(f"Skill {name} was not found at {revision}.")
        files = {}
        for path, (mode, kind, sha) in entries.items():
            if path == upstream.license:
                relative = "UPSTREAM-LICENSE.txt"
            elif path.startswith(f"{exact_root}/"):
                relative = path.removeprefix(f"{exact_root}/")
            else:
                continue
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"Upstream skill contains an unsupported file: {path}.")
            if relative in files or relative == "dev-kit-upstream.json":
                raise ValueError(f"Upstream skill contains a reserved file: {path}.")
            files[relative] = project.File(git("cat-file", "blob", sha), int(mode[-3:], 8))
        if not any("LICENSE" in path.upper() for path in files):
            raise ValueError(f"No redistributable license file found for {name}.")
        return exact_root, files


def sync(args) -> None:
    upstream = UPSTREAMS[args.provider]
    revision = args.revision or upstream.revision
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Use a full lowercase Git commit ID for --revision.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.skill):
        raise ValueError("Use a lowercase hyphenated skill name.")
    if args.command == "install" and not args.reviewed:
        raise ValueError("Run integrations inspect and review the pinned source before installing with --reviewed.")
    relative, files = source_files(upstream, revision, args.skill)
    print(f"Source: https://github.com/{upstream.repo}/tree/{revision}/{quote(relative)}")
    for name, file in sorted(files.items()):
        print(f"{file.signature}  {name}")
    if args.command == "inspect":
        return

    root = Path(args.directory).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}.")
    destination = f".agents/skills/{args.skill}"
    receipt_path = f"{destination}/dev-kit-upstream.json"
    with project.project_lock(root, args.dry_run):
        if project.read(root, project.PENDING):
            raise ValueError("Recover the incomplete project operation before installing skills.")
        installed = project.read(root, receipt_path)
        old_files = {}
        if installed:
            state = json.loads(installed.data)
            if not isinstance(state, dict) or state.get("repository") != upstream.repo or not isinstance(state.get("files"), dict):
                raise ValueError(f"Preserved skill with different provenance at {destination}.")
            old_files = state["files"]
        elif project.path_at(root, destination).exists():
            raise ValueError(f"Preserved existing skill at {destination}.")

        changes = {}
        for name in sorted(files.keys() | old_files.keys()):
            if not name or name.startswith("/") or ".." in Path(name).parts or name == "dev-kit-upstream.json":
                raise ValueError("Invalid path in skill manifest.")
            target = f"{destination}/{name}"
            current = project.read(root, target)
            after = files.get(name)
            if current == after:
                continue
            if current is not None and current.signature != old_files.get(name):
                raise ValueError(f"Preserved customized skill file at {target}.")
            if current is None and name in old_files:
                raise ValueError(f"Preserved locally removed skill file at {target}.")
            changes[target] = current, after

        receipt = project.json_file({
            "repository": upstream.repo,
            "revision": revision,
            "source": relative,
            "files": {name: file.signature for name, file in files.items()},
        })
        if receipt != installed:
            changes[receipt_path] = installed, receipt
        project.apply(root, changes, args.dry_run)


def register(commands) -> None:
    parser = commands.add_parser("integrations", help="Inspect or install pinned optional skills.")
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("list", help="List official upstream sources and pins.").set_defaults(run=catalog)
    for action in ("inspect", "install"):
        command = actions.add_parser(action)
        command.add_argument("provider", choices=UPSTREAMS)
        command.add_argument("skill")
        command.add_argument("--revision", help="Override the default pin with a full commit ID.")
        if action == "install":
            command.add_argument("--directory", default=".")
            command.add_argument("--reviewed", action="store_true", help="Confirm review of files at this revision.")
            command.add_argument("--dry-run", action="store_true")
        command.set_defaults(run=sync)
