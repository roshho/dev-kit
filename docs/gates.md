# Verification and security gates

Run `make setup` to install locked application dependencies and `make verify` to check formatting, lint, types, unit tests, tracked protected paths, and Git whitespace. The minimal profile runs the repository checks and reports application checks as inapplicable. Install Git and Make before verification and Gitleaks and Semgrep before using the submission gates. Docker profiles also need the Docker Compose plugin, a running Docker engine, and Trivy. Use the GitHub release binaries or an OS package manager. `dev-kit doctor` checks the local tools.

For full-stack projects run `make browser-setup` once and `make test-e2e` for browser regression tests. On Linux, `DEV_KIT_BROWSER_DEPS=1 make browser-setup` also installs Playwright’s system dependencies. `make dev` uses ports 8000 (API) and 5173 (frontend). Set `BACKEND_PORT` or `FRONTEND_PORT` to use a different port. `make docker-config` validates a Docker profile without printing resolved environment values. Projects with the PostgreSQL overlay require `POSTGRES_PASSWORD` in the shell or ignored `.env` for Compose. CI uses `ci-compose-validation-only` for Compose validation and image build, which do not start services.

## Git and CI

Run `make hooks` in the generated repository to configure its `.githooks` directory. If the repository already uses Git hooks, keep its existing configuration and chain the generated checks from the existing hooks.

| Gate | What runs |
| --- | --- |
| Pre-commit | Gitleaks on staged content, protected path checks, staged whitespace, and lint when affected application files are staged. Overlapping staged and unstaged edits must match before the same file can be checked. |
| Pre-push | Gitleaks and protected path checks on outbound commit history, then submission verification for every outbound commit tip. A dirty worktree or another tip is verified in a temporary local checkout. |
| `make submission` | Fast verification, builds, integration and browser tests, secret and static scanning, dependency audits, and Trivy for Docker images where applicable. |
| GitHub Actions | Independent engineering, security, browser, and container jobs. Browser and container jobs use the checked-in project profile to determine applicability. |

`make secrets` checks the Git history and a temporary snapshot of tracked and non-ignored files. Local Semgrep rules in `.semgrep.yml` cover unsafe shell execution, YAML loading, JavaScript evaluation, and HTML injection. Semgrep receives local rule definitions, runs with metrics disabled, and reports rule IDs and line numbers without source snippets. Dependency audits query the configured npm advisory endpoint and OSV for package metadata. Trivy downloads a current vulnerability database and fails on high or critical image findings. Findings and unavailable required scanners both return nonzero.

The generated GitHub Actions workflow uses read-only repository permissions and disables persisted checkout credentials. It pins external Actions by commit, Gitleaks and Trivy archives by SHA-256, Semgrep by PyPI version, and Node and uv by version. Select the generated jobs as required checks in the repository's branch protection settings to enforce them on GitHub.

## Codex hooks

Codex CLI 0.172.0 exposes supported `UserPromptSubmit`, `PostToolUse`, and `Stop` hooks. Review the generated `.codex/hooks.json` and `scripts/codex_hook.py`, trust the project, then approve its hook definitions through Codex’s hook trust UI. At prompt submission Gitleaks checks the supplied prompt text; a detected credential or unavailable scanner blocks submission with a message that omits the prompt. The prompt hook only sees text exposed in that event. [Codex hooks documentation](https://learn.chatgpt.com/docs/hooks)

After the first relevant `apply_patch` edit in a turn, the tool hook runs the affected application lint target. On completion the stop hook compares Git state to the prompt’s baseline. Substantive changes run the same verification script as `make verify`. Text-only documentation edits, questions, and planning without code changes avoid that check. Failed verification can request one corrective continuation before reporting any remaining failure. The hook prints the command to run for failure details. In an existing repository, hooks and CI run the shared script directly so a different Makefile can remain in use.

No raw prompts, responses, or tool output are stored by these hooks. A Git-state fingerprint is stored in `.scratch/codex-state/`. Set `DEV_KIT_AUDIT=1` before starting Codex to also record event names and result categories to `.scratch/codex-hooks.jsonl`. The audit command can summarize this file locally.

For VS Code or T3 Code clients that do not run these lifecycle events, use `make verify`, the Git hooks, and CI. Hook execution depends on the Codex runtime and project trust for each client.
