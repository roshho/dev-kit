"""Summarize explicit local Codex logs without retaining transcript content."""
from __future__ import annotations

import collections
import json
import re
from pathlib import Path

from .evaluation import NAME, read_skill

CORRECTION = re.compile(r"\b(?:actually|incorrect|you missed|I meant|that's wrong|that is wrong|please instead)\b", re.I)
ASSUMPTION = re.compile(r"\b(?:never said|wrong assumption|don't assume|do not assume|assumed incorrectly)\b", re.I)
IMPLEMENTATION = re.compile(r"\b(?:implement|fix|refactor|build|add support|update the code)\b", re.I)
SUCCESS_CLAIM = re.compile(r"\b(?:(?:all |the )?(?:tests|checks|verification) (?:have )?passed|verified (?:locally|successfully))\b", re.I)
CHECK = re.compile(r"\b(?:make\s+(?:verify|test|lint|typecheck)|pytest|vitest|playwright test|npm (?:run )?test|unittest|ruff check|tsc --noEmit)\b")
EXIT = re.compile(r"(?:process exited with code|exit(?: code)?)\s*[:=]?\s*(-?\d+)", re.I)
HOOK_EVENTS = {"UserPromptSubmit", "PostToolUse", "Stop"}
HOOK_REJECT = re.compile(r"(?:block|reject|fail|unresolved|missing|timeout|continue|retry)", re.I)

FINDINGS = {
    "correction": ("review", "User wording suggests a correction", "Add a contract or requirement test for repeated misunderstandings."),
    "incorrect-assumption": ("review", "User wording challenges an assumption", "Verify the assumption at the relevant public interface and record the invariant."),
    "repeated-tool-failure": ("medium", "Same tool and command failed multiple times", "Diagnose the first failure and make the command or setup deterministic."),
    "repeated-command": ("review", "Same command occurred at least four times", "Inspect whether a wrapper, clearer diagnostics or simpler workflow removes repeated work."),
    "missing-verification": ("medium", "Implementation wording was followed by completion without an observed successful check", "Verify changed behavior through the project's deterministic checks."),
    "unsupported-claim": ("medium", "Completion wording claims verification without an observed successful check", "Require successful command evidence before reporting verification."),
    "missing-skill-evidence": ("review", "Expected skill read was absent from recorded commands", "Evaluate triggering with a positive and an unrelated prompt."),
    "unwanted-skill-evidence": ("review", "A recorded command read a skill marked unrelated", "Evaluate the skill's description for false positives."),
    "hook-intervention": ("review", "Hook outcome suggests intervention or failure", "Inspect the corresponding local check and confirm its preconditions."),
    "malformed-record": ("review", "Line cannot be interpreted as a JSON object", "Confirm the selected export format and whether the log is complete."),
}


def register(subparsers):
    parser = subparsers.add_parser("audit", help="summarize local Codex events")
    commands = parser.add_subparsers(required=True)
    session = commands.add_parser("session", help="inspect one specified rollout or hook JSONL file")
    session.add_argument("path", type=Path)
    session.add_argument("--json", action="store_true")
    session.add_argument("--expected-skill", action="append", default=[])
    session.add_argument("--unrelated-skill", action="append", default=[])
    session.set_defaults(run=run)


def command_details(payload):
    raw = payload.get("arguments", payload.get("input"))
    if not isinstance(raw, (str, dict)):
        return ""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return ""
    if not isinstance(raw, dict):
        return ""
    value = raw.get("cmd", raw.get("command"))
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return " ".join(value)
    return value if isinstance(value, str) else ""


def command_exit(output):
    if isinstance(output, dict):
        if type(output.get("exit_code")) is int:
            return output["exit_code"]
        output = output.get("content", "")
    if isinstance(output, list):
        output = " ".join(item.get("text", "") for item in output
                          if isinstance(item, dict) and isinstance(item.get("text"), str))
    if isinstance(output, str) and (match := EXIT.search(output[:2000])):
        return int(match.group(1))
    return None


def summarize(stream, expected, unrelated):
    counts = collections.Counter()
    evidence = collections.defaultdict(list)
    failure_groups = collections.defaultdict(list)
    command_groups = collections.defaultdict(list)
    skill_reads = collections.defaultdict(list)
    pending = {}
    implementation = checked = latest_claim = False
    last_line = 0
    source = None

    def record(code, number):
        evidence[code].append(number)

    def record_command(command, number):
        if command:
            command_groups[command].append(number)
            for skill in expected | unrelated:
                if read_skill(command, skill):
                    skill_reads[skill].append(number)

    for number, line in enumerate(stream, 1):
        last_line = number
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
        except ValueError:
            record("malformed-record", number)
            continue
        kind = row.get("type")
        if not isinstance(kind, str):
            continue
        payload = row.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        event = payload.get("type")
        if not isinstance(event, str):
            event = None
        if kind == "devkit.hook":
            source = "dev-kit hooks"
            hook_event = row.get("event")
            if isinstance(hook_event, str) and hook_event in HOOK_EVENTS:
                counts[f"{hook_event} events"] += 1
            outcome = row.get("outcome")
            if isinstance(outcome, str) and HOOK_REJECT.search(outcome):
                record("hook-intervention", number)
            continue
        if kind in {"session_meta", "event_msg", "response_item"}:
            source = "Codex rollout"
        if kind == "event_msg" and event == "task_started":
            counts["turns"] += 1
            implementation = checked = False
        elif kind == "event_msg" and event == "user_message":
            counts["user messages"] += 1
            message = payload.get("message")
            if isinstance(message, str):
                implementation |= bool(IMPLEMENTATION.search(message))
                if CORRECTION.search(message):
                    record("correction", number)
                if ASSUMPTION.search(message):
                    record("incorrect-assumption", number)
        elif kind == "event_msg" and event == "agent_message":
            counts["agent messages"] += 1
        elif kind == "event_msg" and event == "task_complete":
            counts["completed turns"] += 1
            if implementation and not checked:
                record("missing-verification", number)
            message = payload.get("last_agent_message")
            if not checked and isinstance(message, str) and SUCCESS_CLAIM.search(message):
                record("unsupported-claim", number)
        elif kind == "response_item" and event in {"function_call", "custom_tool_call"}:
            counts["tool calls"] += 1
            call = payload.get("call_id")
            command = command_details(payload)
            record_command(command, number)
            if isinstance(call, str):
                pending[call] = command
        elif kind == "response_item" and event in {"function_call_output", "custom_tool_call_output"}:
            call = payload.get("call_id")
            command = pending.pop(call, "") if isinstance(call, str) else ""
            status = command_exit(payload.get("output"))
            if status is not None and status != 0:
                counts["observed failed tool calls"] += 1
                if command:
                    failure_groups[command].append(number)
            if status == 0 and CHECK.search(command):
                counts["observed successful checks"] += 1
                checked = True
        elif kind == "turn.started":
            source = "Codex exec JSONL"
            counts["turns"] += 1
            checked = latest_claim = False
        elif kind == "turn.completed":
            source = "Codex exec JSONL"
            counts["completed turns"] += 1
            if latest_claim and not checked:
                record("unsupported-claim", number)
        elif kind == "item.completed" and isinstance(item := row.get("item"), dict):
            if item.get("type") == "command_execution":
                source = "Codex exec JSONL"
                counts["tool calls"] += 1
                command = item.get("command")
                if isinstance(command, str):
                    record_command(command, number)
                    if item.get("exit_code") == 0 and CHECK.search(command):
                        counts["observed successful checks"] += 1
                        checked = True
                    if type(item.get("exit_code")) is int and item["exit_code"] != 0:
                        counts["observed failed tool calls"] += 1
                        failure_groups[command].append(number)
            if item.get("type") == "agent_message":
                source = "Codex exec JSONL"
                counts["agent messages"] += 1
                message = item.get("text")
                latest_claim = isinstance(message, str) and bool(SUCCESS_CLAIM.search(message))

    if source is None:
        raise ValueError("no supported Codex or dev-kit events found in the selected log")
    for lines in failure_groups.values():
        if len(lines) > 1:
            evidence["repeated-tool-failure"].extend(lines)
    for lines in command_groups.values():
        if len(lines) >= 4:
            evidence["repeated-command"].extend(lines)
    if source != "dev-kit hooks":
        for skill in expected:
            if not skill_reads[skill]:
                record("missing-skill-evidence", last_line)
        for skill in unrelated:
            evidence["unwanted-skill-evidence"].extend(skill_reads[skill])

    findings = []
    for code, lines in sorted(evidence.items()):
        if lines:
            severity, cause, action = FINDINGS[code]
            findings.append({"type": code, "severity": severity, "frequency": len(lines),
                             "evidence_lines": sorted(lines)[:20], "possible_root_cause": cause,
                             "proposed_action": action})
    return {"source": source, "counts": dict(sorted(counts.items())), "findings": findings}


def run(args):
    names = set(args.expected_skill) | set(args.unrelated_skill)
    if any(not NAME.fullmatch(name) for name in names):
        raise ValueError("skill names must use lowercase letters, digits or hyphens")
    if not args.path.is_file():
        raise ValueError("audit requires a local JSONL file")
    try:
        with args.path.open(encoding="utf-8", errors="replace") as stream:
            report = summarize(stream, set(args.expected_skill), set(args.unrelated_skill))
    except OSError as exc:
        raise ValueError("cannot read the selected local event file") from exc
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Local audit · {report['source']}")
        for label, count in report["counts"].items():
            print(f"  {label}  {count}")
        for finding in report["findings"]:
            lines = ", ".join(map(str, finding["evidence_lines"]))
            print(f"\n{finding['severity']} · {finding['possible_root_cause']} · {finding['frequency']} events")
            print(f"  Evidence at lines {lines}. {finding['proposed_action']}")
    return 0
