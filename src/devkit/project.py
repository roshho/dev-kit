"""Compose template layers and apply recoverable project file changes."""

from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

KIT = Path(__file__).resolve().parents[2]
PROFILES = ("minimal", "backend", "frontend", "fullstack")
MANIFEST = ".dev-kit/manifest.json"
ROLLBACK = ".dev-kit/rollback.json"
PENDING = ".dev-kit/pending.json"


@dataclass(frozen=True)
class Project:
    profile: str
    docker: bool
    database: str

    def __post_init__(self):
        if self.profile not in PROFILES or type(self.docker) is not bool:
            raise ValueError("Invalid project profile or Docker setting.")
        if self.docker and self.profile == "minimal":
            raise ValueError("Docker requires an application profile.")
        if self.database not in ("none", "postgres"):
            raise ValueError("Unknown database option.")
        if self.database == "postgres" and (
            not self.docker or self.profile not in ("backend", "fullstack")
        ):
            raise ValueError("PostgreSQL requires --docker and a backend or fullstack profile.")


@dataclass(frozen=True)
class File:
    data: bytes
    mode: int = 0o644

    @property
    def signature(self) -> str:
        return f"{self.mode:o}:{hashlib.sha256(self.data).hexdigest()}"

Change = tuple[File | None, File | None]
Changes = dict[str, Change]


def version() -> str:
    return (KIT / "VERSION").read_text(encoding="ascii").strip()


def version_key(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Expected a template version in MAJOR.MINOR.PATCH form.")
    return tuple(map(int, value.split(".")))


def path_at(root: Path, name: str, *, metadata: bool = False) -> Path:
    name_path = PurePosixPath(name)
    parts = name_path.parts
    if (
        not parts
        or str(name_path) != name
        or name_path.is_absolute()
        or any(part == ".." or part.casefold() == ".git" for part in parts)
        or any(ord(char) < 32 or char == "\\" for char in name)
        or (parts[0].casefold() == ".dev-kit" and not metadata)
    ):
        raise ValueError(f"Unsafe relative path {name!r}.")
    cursor = root
    for part in parts:
        cursor /= part
        if cursor.is_symlink():
            raise ValueError(f"Refusing to follow symlink {cursor}.")
        if cursor != root / name and cursor.exists() and not cursor.is_dir():
            raise ValueError(f"Expected a directory at {cursor}.")
    return cursor


def read(root: Path, name: str) -> File | None:
    path = path_at(root, name, metadata=name in (MANIFEST, ROLLBACK, PENDING))
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"Expected a regular file at {path}.")
    return File(path.read_bytes(), stat.S_IMODE(mode) & 0o777)


def write(root: Path, name: str, file: File | None, *, new: bool = False) -> None:
    path = path_at(root, name, metadata=name in (MANIFEST, ROLLBACK, PENDING))
    if file is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(file.data)
            handle.flush()
            os.fchmod(handle.fileno(), file.mode)
            os.fsync(handle.fileno())
            if new:
                os.link(temp, path)
            else:
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


@contextmanager
def project_lock(root: Path, preview: bool):
    if preview:
        yield
        return
    root.mkdir(parents=True, exist_ok=True)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        yield
    finally:
        os.close(directory)


def json_file(value: object, mode: int = 0o644) -> File:
    return File((json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), mode)


def installation(root: Path) -> tuple[Project, str, dict[str, str]] | None:
    file = read(root, MANIFEST)
    if file is None:
        return None
    value = json.loads(file.data)
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported project manifest schema.")
    try:
        project = Project(value["profile"], value["docker"], value["database"])
        release = value["version"]
        entries = value["files"]
    except KeyError as error:
        raise ValueError(f"Missing manifest field {error}.") from error
    version_key(release)
    if not isinstance(entries, dict):
        raise ValueError("Invalid manifest file list.")
    for name, signature in entries.items():
        path_at(root, name)
        if not isinstance(signature, str) or not re.fullmatch(r"[0-7]{1,3}:[0-9a-f]{64}", signature):
            raise ValueError(f"Invalid manifest signature for {name}.")
    return project, release, entries


def profile_layers(project: Project) -> list[str]:
    layers = ["base"]
    apps = (
        ["backend", "frontend"]
        if project.profile == "fullstack"
        else [project.profile] if project.profile != "minimal" else []
    )
    layers.extend(apps)
    if project.profile == "fullstack":
        layers.append("fullstack")
    if project.docker:
        layers.extend(f"docker/{app}" for app in apps)
        compose = project.profile if len(apps) == 2 else f"{project.profile}-only"
        layers.append(f"docker/{compose}")
    if project.database == "postgres":
        layers.append("database")
    return layers


def render(project: Project) -> dict[str, File]:
    files: dict[str, File] = {}
    casefolded: set[str] = set()

    def add(name: str, source: Path, text: bytes | None = None):
        if source.is_symlink() or name.casefold() in casefolded:
            raise ValueError(f"Unsupported template symlink or duplicate path at {source}.")
        casefolded.add(name.casefold())
        mode = 0o755 if source.stat().st_mode & 0o111 else 0o644
        files[name] = File(source.read_bytes() if text is None else text, mode)

    for layer in profile_layers(project):
        directory = KIT / "templates" / layer
        if not directory.is_dir():
            raise ValueError(f"Missing template layer {layer}.")
        for source in sorted(directory.rglob("*")):
            name = source.relative_to(directory).as_posix()
            if "__pycache__" in source.parts:
                continue
            if source.is_symlink():
                raise ValueError(f"Unsupported template symlink at {source}.")
            if source.is_file():
                data = None
                if layer == "base" and name in ("README.md", "ARCHITECTURE.md"):
                    data = source.read_bytes().replace(b"{{PROFILE}}", project.profile.encode())
                add(name, source, data)
    for skill in ("init-project", "ambitious-objective", "skill-evaluator"):
        directory = KIT / "skills" / skill
        for source in sorted(directory.rglob("*")):
            if source.is_file():
                add(f".agents/skills/{skill}/{source.relative_to(directory).as_posix()}", source)
        if f".agents/skills/{skill}/SKILL.md" not in files:
            raise ValueError(f"Missing skill definition for {skill}.")
    return files


def serialise(changes: Changes) -> dict:
    def pack(file: File | None) -> dict | None:
        if file is None:
            return None
        return {"data": base64.b64encode(file.data).decode("ascii"), "mode": file.mode}

    return {name: [pack(before), pack(after)] for name, (before, after) in changes.items()}


def deserialise(file: File, *, allow_rollback: bool = False) -> Changes:
    def unpack(value: dict | None) -> File | None:
        if value is None:
            return None
        if type(value.get("mode")) is not int or not 0 <= value["mode"] <= 0o777:
            raise ValueError("Invalid saved file mode.")
        return File(base64.b64decode(value["data"], validate=True), value["mode"])

    try:
        packed = json.loads(file.data)
        if not isinstance(packed, dict):
            raise ValueError("Invalid transaction file.")
        for name in packed:
            if name.startswith(".dev-kit/") and name not in (
                (MANIFEST, ROLLBACK) if allow_rollback else (MANIFEST,)
            ):
                raise ValueError(f"Invalid transaction path {name}.")
        return {name: (unpack(before), unpack(after)) for name, (before, after) in packed.items()}
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Invalid transaction file.") from error


def preflight(root: Path, changes: Changes, *, recover: bool = False) -> None:
    conflicts = []
    for name, (before, after) in changes.items():
        current = read(root, name)
        if current != before and (not recover or current != after):
            conflicts.append(name)
    if conflicts:
        raise ValueError("Files changed since the operation was planned: " + ", ".join(conflicts))


def recover_transaction(root: Path, pending: File, preview: bool) -> None:
    changes = deserialise(pending, allow_rollback=True)
    preflight(root, changes, recover=True)
    for name, (before, after) in reversed(tuple(changes.items())):
        if before != after and read(root, name) != before:
            print(f"restore {name}")
            if not preview:
                write(root, name, before, new=after is None)
    if not preview:
        write(root, PENDING, None)


def apply(root: Path, changes: Changes, preview: bool) -> None:
    if not changes:
        print("No files to write.")
        return
    preflight(root, changes)
    for name, (before, after) in changes.items():
        action = "remove" if after is None else "add" if before is None else "replace"
        print(f"{action} {name}")
    if preview:
        return
    pending = json_file(serialise(changes), 0o600)
    write(root, PENDING, pending, new=True)
    applied = {}
    try:
        for name, (before, after) in changes.items():
            if read(root, name) != before:
                raise ValueError(f"{name} changed during the operation.")
            write(root, name, after, new=before is None)
            applied[name] = before, after
    except (OSError, ValueError):
        recover_transaction(root, json_file(serialise(applied)), False)
        raise
    write(root, PENDING, None)


def plan(
    root: Path, project: Project, old: dict[str, str], *, upgrading: bool
) -> Changes:
    templates = render(project)
    managed = old.copy()
    changes: Changes = {}
    conflicts = []

    for name in sorted(old.keys() | templates.keys()):
        previous = old.get(name)
        desired = templates.get(name)
        current = read(root, name)
        if previous is None and current is not None:
            print(f"preserve {name} (existing file)")
            continue
        if previous is not None and (current is None or current.signature != previous):
            if upgrading and (desired is None or desired.signature != previous) and current != desired:
                conflicts.append(name)
                continue
            if current != desired:
                print(f"preserve {name} (locally changed)")
                continue
        if desired is None:
            managed.pop(name)
        else:
            managed[name] = desired.signature
        if current != desired:
            changes[name] = current, desired

    if conflicts:
        raise ValueError("Template changes overlap local edits: " + ", ".join(conflicts))
    current_manifest = read(root, MANIFEST)
    new_manifest = json_file({"schema": 1, "version": version(), **asdict(project), "files": managed})
    if current_manifest != new_manifest:
        changes[MANIFEST] = current_manifest, new_manifest
    return changes


def init(root: Path, profile: str | None, docker: bool | None, database: str | None, preview: bool) -> None:
    if not root.exists():
        Project(profile or "minimal", bool(docker), database or "none")
    with project_lock(root, preview):
        if read(root, PENDING):
            raise ValueError("An incomplete operation exists. Run dev-kit update --recover.")
        installed = installation(root)
        if installed:
            previous, release, owned = installed
            project = Project(profile or previous.profile, previous.docker if docker is None else docker,
                              database or previous.database)
            if project != previous:
                raise ValueError("Project options are recorded at initialization.")
            if release != version():
                raise ValueError(f"Project uses kit {release}. Use dev-kit update with a newer checkout.")
        else:
            project, owned = Project(profile or "minimal", bool(docker), database or "none"), {}
        apply(root, plan(root, project, owned, upgrading=False), preview)
        print(f"{'Preview for' if preview else 'Initialized'} {project.profile} at {root} (kit {version()}).")


def update(root: Path, *, preview: bool, rollback: bool, recover: bool) -> None:
    if not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}.")
    with project_lock(root, preview):
        pending = read(root, PENDING)
        if recover:
            if pending is None:
                raise ValueError("No incomplete operation to recover.")
            recover_transaction(root, pending, preview)
            return
        if pending:
            raise ValueError("An incomplete operation exists. Run dev-kit update --recover.")
        installed = installation(root)
        if installed is None:
            raise ValueError("Run dev-kit init before updating this project.")
        saved = read(root, ROLLBACK)
        if rollback:
            if saved is None:
                raise ValueError("No local upgrade to roll back.")
            changes = {name: (after, before) for name, (before, after) in deserialise(saved).items()}
            changes[ROLLBACK] = saved, None
            apply(root, changes, preview)
            return
        project, release, owned = installed
        if version_key(version()) < version_key(release):
            raise ValueError(f"Installed kit {release} is newer than this checkout ({version()}).")
        if version() == release:
            print(f"Project already uses kit {release}.")
            return
        changes = plan(root, project, owned, upgrading=True)
        changes[ROLLBACK] = saved, json_file(serialise(changes), 0o600)
        apply(root, changes, preview)
