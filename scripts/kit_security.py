"""Scan repository history and Git-visible source without emitting matched values."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "templates/base"


def security() -> int:
    for tool in ("git", "gitleaks", "semgrep"):
        if not shutil.which(tool):
            print(f"{tool} is required for make security. See docs/gates.md.", file=sys.stderr)
            return 1

    leaks = ("--no-banner", "--no-color", "--redact=100", "--ignore-gitleaks-allow",
             "--config", CONFIG / ".gitleaks.toml")
    results = [subprocess.run(
        ["gitleaks", "git", *leaks, "--log-opts=--all --full-history -m", "."],
        cwd=ROOT, check=False,
    ).returncode]
    files = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
    )
    with tempfile.TemporaryDirectory(prefix="dev-kit-security-") as directory:
        temp = Path(directory)
        snapshot = temp / "source"
        snapshot.mkdir()
        for name in sorted({os.fsdecode(path) for path in files.split(b"\0") if path}):
            source = ROOT / name
            if source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(ROOT):
                target = snapshot / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

        results.append(subprocess.run(
            ["gitleaks", "dir", *leaks, "."], cwd=snapshot, check=False,
        ).returncode)
        environment = dict(os.environ, SEMGREP_LOG_FILE=str(temp / "semgrep.log"),
                           SEMGREP_SETTINGS_FILE=str(temp / "semgrep.yml"))
        environment.pop("SEMGREP_APP_TOKEN", None)
        if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
            environment.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")
        scan = subprocess.run(
            ["semgrep", "scan", "--config", CONFIG / ".semgrep.yml", "--metrics=off",
             "--disable-version-check", "--error", "--strict", "--json", "."],
            cwd=snapshot, env=environment, capture_output=True, check=False,
        )
        try:
            report = json.loads(scan.stdout)
        except ValueError:
            print(f"Semgrep did not produce a report (exit {scan.returncode}).", file=sys.stderr)
            return 1
        for finding in report.get("results", ()):
            print(f"{ascii(finding['path'])}:{finding['start']['line']}: {finding['check_id']}")
        findings = len(report.get("results", ()))
        errors = len(report.get("errors", ()))
        print(f"Semgrep: {findings} finding(s), {errors} scan error(s).")
        return int(any(results) or bool(scan.returncode or findings or errors))


if __name__ == "__main__":
    raise SystemExit(security())
