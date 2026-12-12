import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1]
CLI = KIT / 'bin/dev-kit'


class AuditTests(unittest.TestCase):
    def report(self, records, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_text("".join(json.dumps(record) + "\n" for record in records))
            result = subprocess.run(
                [sys.executable, str(CLI), "audit", "session", str(path), "--json", *args],
                cwd=directory, text=True, capture_output=True, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout), result.stdout

    def test_rollout_audit_reports_line_numbers_and_omits_sensitive_content(self):
        def rollout(kind, event, **fields):
            return {"type": kind, "payload": {"type": event, **fields}}

        records = [
            rollout("event_msg", "task_started"),
            rollout("event_msg", "user_message", message="Actually, fix the internal-account-72 requirement."),
        ]
        for call in ("one", "two"):
            records.extend([
                rollout("response_item", "function_call", call_id=call,
                        arguments=json.dumps({"cmd": "make verify"})),
                rollout("response_item", "function_call_output", call_id=call, output="Process exited with code 1"),
            ])
        records.append(rollout("event_msg", "task_complete", last_agent_message="All tests passed."))
        report, output = self.report(records, "--expected-skill", "review")
        findings = {item["type"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"correction", "missing-verification", "unsupported-claim",
                                        "repeated-tool-failure", "missing-skill-evidence"})
        self.assertEqual(findings["repeated-tool-failure"]["evidence_lines"], [4, 6])
        self.assertNotIn("internal-account-72", output)
        self.assertNotIn("make verify", output)

    def test_hook_audit_ignores_unknown_fields(self):
        report, output = self.report([
            {"type": "devkit.hook", "event": "Stop", "outcome": "verify-blocked", "prompt": "private-session"},
            {"type": "devkit.hook", "event": "Stop", "outcome": "verified"},
        ])
        self.assertEqual(report["counts"], {"Stop events": 2})
        self.assertEqual(report["findings"][0]["evidence_lines"], [1])
        self.assertNotIn("private-session", output)

    def test_exec_events_require_observed_verification_for_each_turn(self):
        claim = {"type": "item.completed", "item": {"type": "agent_message", "text": "All tests passed."}}
        check = {"type": "item.completed", "item": {"type": "command_execution", "command": "make verify",
                                                    "exit_code": 0, "status": "completed"}}
        report, output = self.report([
            {"type": "turn.started"}, check, claim, {"type": "turn.completed"},
            {"type": "turn.started"}, claim, {"type": "turn.completed"},
        ])
        self.assertEqual(report["counts"]["observed successful checks"], 1)
        self.assertEqual(report["findings"][0]["type"], "unsupported-claim")
        self.assertEqual(report["findings"][0]["evidence_lines"], [7])
        self.assertNotIn("All tests passed.", output)


if __name__ == "__main__":
    unittest.main()
