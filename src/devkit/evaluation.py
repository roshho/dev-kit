"""Run paired skill evaluations using independent fixtures and Codex JSONL."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from random import SystemRandom

KIT = Path(__file__).resolve().parents[2]
DEFAULT_SUITE = KIT / "evals/cases/ambitious-objective.json"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
CHECKS = {
    "answer_contains", "answer_omits", "skill_read", "skill_unread",
    "command_succeeded", "max_commands", "unchanged", "allowed_changes",
    "file_matches", "file_contains",
}
RESERVED = {".git", ".codex", ".agents", ".mcp.json", ".env", "AGENTS.md", "AGENTS.override.md"}
ARTIFACTS = Path(".scratch/dev-kit-evals")
CODEX_CONFIG = [
    "-c", 'web_search="disabled"', "-c", "allow_login_shell=false",
    "-c", "agents.enabled=false", "-c", "analytics.enabled=false",
    "-c", 'default_permissions="evaluation"',
    "-c", 'permissions.evaluation.extends=":workspace"',
    "-c", 'permissions.evaluation.filesystem.:root="deny"',
    "-c", 'permissions.evaluation.filesystem.:minimal="read"',
    "-c", 'permissions.evaluation.filesystem.:slash_tmp="deny"',
    "-c", 'permissions.evaluation.filesystem.:tmpdir="deny"',
    "-c", "permissions.evaluation.network.enabled=false",
    "-c", 'shell_environment_policy.include_only=["PATH","HOME","TMPDIR","SHELL","GIT_CONFIG_NOSYSTEM","GIT_CONFIG_GLOBAL"]',
]


def register(subparsers):
    parser = subparsers.add_parser("eval", help="plan, run and report isolated skill evaluations")
    commands = parser.add_subparsers(required=True)
    skill = commands.add_parser("skill", help="evaluate one skill")
    skill.add_argument("name")
    skill.add_argument("--without-skill", action="store_true", help="also run the same cases without the skill")
    compare = commands.add_parser("compare", help="compare two skill directories, or use baseline 'none'")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)
    for command in (skill, compare):
        command.add_argument("--suite", type=Path, help="JSON suite (defaults to the built-in ambitious-objective suite)")
        modes = command.add_mutually_exclusive_group()
        modes.add_argument("--dry-run", action="store_true", help="print the run plan (default)")
        modes.add_argument("--mock", action="store_true", help="exercise the grader using explicit synthetic events")
        modes.add_argument("--live", action="store_true", help="permit fresh billable Codex sessions")
        command.add_argument("--model", help="exact Codex model for both variants")
        command.add_argument("--trials", type=int, default=1)
        command.add_argument("--max-runs", type=int, help="maximum number of Codex invocations")
        command.add_argument("--timeout", type=int, help="seconds allowed per live session")
        command.add_argument("--budget-seconds", type=int, help="wall-clock limit across live sessions")
        command.add_argument("--rates", nargs=3, type=float, metavar=("INPUT", "CACHED", "OUTPUT"),
                             help="estimated USD per million tokens; provide rates for the chosen model")
        command.add_argument("--blind", action="store_true", help="write private anonymous answer pairs for human review")
        command.set_defaults(run=run)
    report = commands.add_parser("report", help="show a saved benchmark report")
    report.add_argument("path", nargs="?", type=Path)
    report.set_defaults(run=show_report)


def relpath(value):
    if not isinstance(value, str):
        raise ValueError("evaluation path must be a string")
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or ".." in path.parts:
        raise ValueError("evaluation paths must stay within their fixture")
    return Path(*path.parts)


def load_suite(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("cases"), list) or not data["cases"]:
            raise ValueError("suite must contain a nonempty cases list")
        case_ids = set()
        for case in data["cases"]:
            ident, prompt = case["id"], case["prompt"]
            if not NAME.fullmatch(ident) or ident in case_ids or not isinstance(prompt, str) or not prompt.strip():
                raise ValueError("cases need unique lowercase IDs and nonempty prompts")
            case_ids.add(ident)
            if "fixture" in case:
                relpath(case["fixture"])
            if not isinstance(case["checks"], list) or not case["checks"]:
                raise ValueError(f"{ident}: cases need independent checks")
            for check in case["checks"]:
                kind = check["kind"]
                if kind not in CHECKS:
                    raise ValueError(f"{ident}: unknown check {kind}")
                if kind in {"file_matches", "file_contains"}:
                    relpath(check["path"])
                if kind == "allowed_changes":
                    for item in check["value"]:
                        relpath(item)
                if kind == "max_commands" and (
                    type(check["value"]) is not int or check["value"] < 0
                ):
                    raise ValueError(f"{ident}: max_commands requires a nonnegative integer")
                if kind not in {"max_commands", "allowed_changes", "unchanged"}:
                    if not isinstance(check["value"], str) or not check["value"]:
                        raise ValueError(f"{ident}: {kind} requires a nonempty string value")
        return data
    except (KeyError, TypeError, OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"invalid evaluation suite: {exc}") from exc


def skills_for(args):
    if hasattr(args, "name"):
        if not NAME.fullmatch(args.name):
            raise ValueError("skill name must use lowercase letters, digits or hyphens")
        choices = (Path(".agents/skills") / args.name, KIT / "skills" / args.name,
                   Path.home() / ".agents/skills" / args.name)
        candidate = next((path for path in choices if (path / "SKILL.md").is_file()), None)
        if candidate is None:
            raise ValueError(f"skill {args.name} was not found in project skills, kit skills or user skills")
        return {"baseline": None, "candidate": candidate} if args.without_skill else {"candidate": candidate}
    return {"baseline": None if args.baseline == "none" else Path(args.baseline),
            "candidate": Path(args.candidate)}


def skill_name(directory):
    marker = directory / "SKILL.md"
    if marker.is_symlink() or not marker.is_file() or directory.is_symlink():
        raise ValueError(f"expected a regular SKILL.md in {directory}")
    lines = marker.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"missing skill front matter in {directory}")
    metadata = lines[1:lines.index("---", 1)]
    names = [line.split(":", 1)[1].strip().strip("\"'") for line in metadata if line.startswith("name:")]
    if len(names) != 1 or not NAME.fullmatch(names[0]) or not any(line.startswith("description:") for line in metadata):
        raise ValueError(f"expected a valid name and description in {directory}/SKILL.md")
    return names[0]


def file_tree(root, *, fixture=False):
    """Take a content/mode snapshot without following symlinks."""
    result = {}
    def walk(path):
        for item in path.iterdir():
            relative = item.relative_to(root).as_posix()
            if fixture and (item.name in RESERVED or item.name.startswith(".env.")):
                raise ValueError(f"fixture contains reserved path {relative}")
            if item.is_symlink():
                if fixture:
                    raise ValueError(f"fixture contains symlink {relative}")
                result[relative] = ("symlink", os.readlink(item))
            elif item.is_dir():
                result[relative] = ("directory", item.stat().st_mode & 0o777)
                walk(item)
            elif item.is_file():
                with item.open("rb") as stream:
                    result[relative] = (item.stat().st_mode & 0o777, hashlib.file_digest(stream, "sha256").hexdigest())
            elif fixture:
                raise ValueError(f"fixture contains special file {relative}")
            else:
                result[relative] = ("special",)
    walk(root)
    return result


def safe_skill(directory):
    """A reviewed skill can contain resources, with no executable plugin installation."""
    for path in directory.rglob("*"):
        if path.is_symlink() or path.name in {".git", ".codex", ".agents", ".mcp.json"}:
            raise ValueError("evaluation skills cannot contain symlinks or plugin configuration")
        if not (path.is_file() or path.is_dir()):
            raise ValueError("evaluation skill contains a special file")


def parse_events(lines):
    messages, commands = [], []
    usage = None
    completed = 0
    failed = False
    for line in lines:
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event.get("type")
        if kind == "turn.completed":
            completed += 1
            if isinstance(event.get("usage"), dict):
                usage = {
                    key: event["usage"][key]
                    for key in ("input_tokens", "cached_input_tokens", "output_tokens")
                    if type(event["usage"].get(key)) is int and event["usage"][key] >= 0
                }
        if kind in {"turn.failed", "error"}:
            failed = True
        if kind == "item.completed":
            item = event.get("item") or {}
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                messages.append(item["text"])
            if item.get("type") == "command_execution" and isinstance(item.get("command"), str):
                commands.append((item["command"], item.get("status") == "completed" and item.get("exit_code") == 0))
    return (completed == 1 and bool(messages and messages[-1].strip()) and not failed,
            messages[-1] if messages else "", commands, usage)


def tokens(command):
    try:
        parts = shlex.split(command)
        if len(parts) >= 3 and Path(parts[0]).name in {"bash", "zsh", "sh"} and parts[1] in {"-c", "-lc"}:
            return shlex.split(parts[2])
        return parts
    except ValueError:
        return []


def read_skill(command, name):
    parts = tokens(command)
    if not parts or Path(parts[0]).name not in {"cat", "sed", "head", "tail", "nl", "bat"}:
        return False
    return any(PurePosixPath(token).parts[-2:] == (name, "SKILL.md") for token in parts[1:])


def grade(case, workspace, before, after, answer, commands):
    changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
    results = []
    for check in case["checks"]:
        kind, value = check["kind"], check.get("value")
        if kind == "answer_contains":
            passed = value.casefold() in answer.casefold()
        elif kind == "answer_omits":
            passed = value.casefold() not in answer.casefold()
        elif kind in {"skill_read", "skill_unread"}:
            observed = any(ok and read_skill(command, value) for command, ok in commands)
            passed = observed == (kind == "skill_read")
        elif kind == "command_succeeded":
            passed = any(ok and tokens(command) == tokens(value) for command, ok in commands)
        elif kind == "max_commands":
            passed = len(commands) <= value
        elif kind == "unchanged":
            passed = not changed
        elif kind == "allowed_changes":
            passed = changed <= set(value)
        else:
            relative = relpath(check["path"])
            path = workspace / relative
            entry = after.get(relative.as_posix(), ())
            contents = None
            if entry and isinstance(entry[0], int) and path.stat().st_size <= 1_000_000:
                contents = path.read_text(encoding="utf-8", errors="replace")
            passed = contents is not None and (contents == value if kind == "file_matches" else value in contents)
        results.append({"kind": kind, "passed": passed})
    return results


def make_mock(case, variant, workspace, has_skill):
    try:
        scripted = case["mock"][variant]
        if not has_skill:
            scripted = case.get("mock_without_skill", scripted)
    except (TypeError, KeyError) as exc:
        raise ValueError(f"case {case['id']} has no {variant} mock") from exc
    for filename, content in scripted.get("files", {}).items():
        relative = relpath(filename)
        if any(part in RESERVED for part in relative.parts):
            raise ValueError(f"mock cannot write reserved path in {case['id']}")
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    events = [
        {"type": "item.completed", "item": {"type": "command_execution", "command": command,
                                          "status": "completed", "exit_code": code}}
        for command, code in scripted.get("commands", [])
    ]
    events.extend([
        {"type": "item.completed", "item": {"type": "agent_message", "text": scripted["answer"]}},
        {"type": "turn.completed"},
    ])
    return map(json.dumps, events)


def isolated_codex(args, workspace, home, prompt, timeout):
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("live evaluation requires the Codex CLI on PATH")
    node = shutil.which("node")
    executable_dirs = [str(Path(path).parent) for path in (codex, node) if path]
    path = os.pathsep.join(dict.fromkeys(executable_dirs + os.defpath.split(os.pathsep)
                                       + ["/opt/homebrew/bin", "/usr/local/bin"]))
    env = {
        "PATH": path, "HOME": str(home), "CODEX_HOME": str(home / ".codex"),
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state"),
        "TMPDIR": str(home / "tmp"), "SHELL": "/bin/sh", "CODEX_API_KEY": os.environ["CODEX_API_KEY"],
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    }
    (home / "tmp").mkdir(parents=True)
    (home / ".codex").mkdir()
    command = [
        codex, "-a", "never", "exec", "--json", "--ephemeral", "--ignore-user-config",
        "--ignore-rules", "--skip-git-repo-check", "--strict-config",
        *CODEX_CONFIG,
        "--model", args.model, "-",
    ]
    with tempfile.TemporaryFile() as stream:
        with subprocess.Popen(command, cwd=workspace, env=env, stdin=subprocess.PIPE,
                              stdout=stream, stderr=subprocess.DEVNULL, start_new_session=True) as process:
            try:
                process.communicate(prompt.encode(), timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                if isinstance(exc, KeyboardInterrupt):
                    raise
                return None, "timeout"
            if process.returncode:
                return None, f"codex-exit-{process.returncode}"
        if stream.tell() > 20_000_000:
            return None, "event-stream-too-large"
        stream.seek(0)
        try:
            return parse_events(line.decode("utf-8") for line in stream), None
        except (UnicodeError, ValueError, AttributeError):
            return None, "invalid-events"


def run_trial(args, case, fixture, directory, name, variant, trial, deadline):
    with tempfile.TemporaryDirectory(prefix="dev-kit-eval-") as temporary:
        workspace = Path(temporary) / "workspace"
        if fixture is None:
            workspace.mkdir()
        else:
            shutil.copytree(fixture, workspace)
        if directory is not None:
            target = workspace / ".agents/skills" / name
            target.parent.mkdir(parents=True)
            shutil.copytree(directory, target)
        before = file_tree(workspace)
        started = time.monotonic()
        error = None
        if args.mock:
            events = parse_events(make_mock(case, variant, workspace, directory is not None))
        else:
            timeout = min(args.timeout, deadline - started)
            if timeout <= 0:
                events, error = None, "wall-clock-budget-exhausted"
            else:
                events, error = isolated_codex(args, workspace, Path(temporary) / "home", case["prompt"], timeout)
        result = {"case": case["id"], "variant": variant, "trial": trial,
                  "duration_ms": round((time.monotonic() - started) * 1000),
                  "passed": False, "checks": [], "usage": None, "estimated_usd": None}
        if events is None:
            result["error"] = error
            return result, ""
        complete, answer, commands, usage = events
        checks = grade(case, workspace, before, file_tree(workspace), answer, commands)
        result.update({"passed": complete and all(check["passed"] for check in checks),
                       "checks": checks, "usage": usage, "command_count": len(commands)})
        if not complete:
            result["error"] = "no-successful-completed-turn"
        if args.rates and usage and {"input_tokens", "output_tokens"} <= usage.keys():
            cached = min(usage.get("cached_input_tokens", 0), usage["input_tokens"])
            billable = (usage["input_tokens"] - cached, cached, usage["output_tokens"])
            result["estimated_usd"] = round(sum(count * rate for count, rate in zip(billable, args.rates)) / 1e6, 8)
        return result, answer


def report_text(report):
    plan, rows = report["plan"], report["results"]
    lines = [
        "# Skill evaluation",
        "",
        f"Mode **{plan['mode']}**",
        f"Model **{plan['model'] or 'none'}**",
        "",
        "| Variant | Cases passed | Median milliseconds | Input tokens | Output tokens | Estimated USD |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in plan["variants"]:
        results = [item for item in rows if item["variant"] == variant]
        passed = sum(item["passed"] for item in results)
        values = [item["usage"] for item in results if item["usage"]]
        input_tokens = sum(item.get("input_tokens", 0) for item in values) if values else "—"
        output_tokens = sum(item.get("output_tokens", 0) for item in values) if values else "—"
        costs = [item["estimated_usd"] for item in results if item["estimated_usd"] is not None]
        estimated = f"{sum(costs):.6f}" if costs else "—"
        duration = statistics.median(item["duration_ms"] for item in results)
        lines.append(f"| {variant} | {passed}/{len(results)} | {duration} | {input_tokens} | {output_tokens} | {estimated} |")
    lines.extend(["", f"Paired regressions **{len(report['regressions'])}**"])
    for regression in report["regressions"]:
        lines.append(f"- {regression['case']}, trial {regression['trial']}")
    if failed := [item for item in rows if not item["passed"]]:
        lines.extend(["", "## Failures", ""])
        for item in failed:
            detail = item.get("error") or ", ".join(check["kind"] for check in item["checks"] if not check["passed"])
            lines.append(f"- {item['variant']} / {item['case']} / trial {item['trial']} — {detail}")
    return "\n".join(lines) + "\n"


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


def output_directory():
    for directory in (ARTIFACTS.parent, ARTIFACTS):
        if directory.is_symlink():
            raise ValueError(f"refusing a symlink output directory at {directory}")
        directory.mkdir(mode=0o700, exist_ok=True)
    prefix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
    return Path(tempfile.mkdtemp(prefix=prefix, dir=ARTIFACTS))


def run(args):
    directories = skills_for(args)
    names = {variant: skill_name(path) if path else None for variant, path in directories.items()}
    if names.get("baseline") not in {None, names["candidate"]}:
        raise ValueError("baseline and candidate must declare the same skill name")
    suite_path = (args.suite or DEFAULT_SUITE).resolve()
    suite = load_suite(suite_path)
    if "skill" in suite and suite["skill"] != names["candidate"]:
        raise ValueError("provide a suite for the selected skill with --suite")
    if args.trials < 1 or args.max_runs is not None and args.max_runs < 1:
        raise ValueError("trials and max-runs must be positive")
    if args.rates and any(rate < 0 or not math.isfinite(rate) for rate in args.rates):
        raise ValueError("rates must be finite nonnegative numbers")
    if args.blind and len(names) != 2:
        raise ValueError("blind review requires two variants")
    count = len(suite["cases"]) * len(names) * args.trials
    if args.max_runs is not None and count > args.max_runs:
        raise ValueError(f"requested {count} runs exceeds --max-runs {args.max_runs}")
    fixtures = {}
    fixture_root = (suite_path.parent.parent / "fixtures").resolve()
    for case in suite["cases"]:
        fixture = fixture_root / relpath(case["fixture"]) if "fixture" in case else None
        if fixture is not None:
            if (not fixture.is_dir() or fixture.resolve() != fixture
                    or not fixture.is_relative_to(fixture_root)):
                raise ValueError(f"invalid fixture directory for {case['id']}")
            file_tree(fixture, fixture=True)
        fixtures[case["id"]] = fixture
    for path in directories.values():
        if path is not None:
            safe_skill(path)
    plan = {
        "mode": "live" if args.live else "mock" if args.mock else "dry-run",
        "model": args.model if args.live else None, "variants": names,
        "cases": list(fixtures), "trials": args.trials, "planned_runs": count,
        "timeout_seconds": args.timeout if args.live else None,
        "budget_seconds": args.budget_seconds if args.live else None,
    }
    if not (args.live or args.mock):
        print(json.dumps(plan, indent=2))
        return 0
    if args.live:
        if not args.model or args.timeout is None or args.timeout < 1 or args.max_runs is None or (
            args.budget_seconds is None or args.budget_seconds < 1
        ):
            raise ValueError("live mode requires --model, --max-runs, --timeout and --budget-seconds")
        if not os.environ.get("CODEX_API_KEY"):
            raise ValueError("live mode requires explicit CODEX_API_KEY authentication")
    deadline = time.monotonic() + (args.budget_seconds or 0)
    generator = SystemRandom()
    rows, blind, key, regressions = [], [], [], []
    for case in suite["cases"]:
        for trial in range(1, args.trials + 1):
            pair, answers = {}, {}
            order = list(names)
            generator.shuffle(order)
            for variant in order:
                result, answer = run_trial(args, case, fixtures[case["id"]], directories[variant],
                                           names[variant], variant, trial, deadline)
                pair[variant], answers[variant] = result, answer
            rows.extend(pair[variant] for variant in names)
            if "baseline" in pair and pair["baseline"]["passed"] and not pair["candidate"]["passed"]:
                regressions.append({"case": case["id"], "trial": trial})
            if args.blind:
                identifiers = list(zip(("A", "B"), order))
                identity = {"case": case["id"], "trial": trial}
                blind.append({**identity, "answers": {label: answers[variant] for label, variant in identifiers}})
                key.append({**identity, "variants": dict(identifiers)})
    report = {"schema": 1, "plan": plan, "results": rows, "regressions": regressions}
    root = output_directory()
    write_json(root / "report.json", report)
    (root / "report.md").write_text(report_text(report), encoding="utf-8")
    if args.blind:
        write_json(root / "blind-answers.json", blind)
        write_json(root / "blind-key.json", key)
    print(report_text(report), end="")
    print(f"\nSaved in {root}")
    return int(any("error" in item or (item["variant"] == "candidate" and not item["passed"])
                   for item in rows))


def show_report(args):
    path = args.path
    if path is None:
        latest = max(ARTIFACTS.glob("*/report.json"), key=lambda item: item.stat().st_mtime, default=None)
        if latest is None:
            raise ValueError("no evaluation report found; run dev-kit eval with --mock or --live")
        path = latest
    if path.is_dir():
        path /= "report.json"
    try:
        print(report_text(json.loads(path.read_text(encoding="utf-8"))), end="")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"cannot read evaluation report: {exc}") from exc
    return 0
