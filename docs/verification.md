# Verification record

Development kit release 1.0.0 was verified in disposable repositories on macOS and in a Linux container. The checks used synthetic credentials and local browser fixtures.

## Repository structure

| Location | Contents |
| --- | --- |
| `bin/`, `src/devkit/`, `VERSION` | CLI, template transactions, upstream sync, feature-map skill, evaluation, and auditing |
| `templates/` | Common verification and docs, app layers, browser tests, optional images and Compose overlays |
| `skills/` | The three custom skill definitions |
| `evals/`, `tests/` | Independent skill cases and fixtures, CLI acceptance, and gate tests |
| `scripts/`, `.github/workflows/` | Repository security checks, ordinary CI, and manual skill evaluation |
| `docs/`, `WORKFLOW.md` | Architecture, operating instructions, upstream pins, and verification record |

## Kit and security checks

| Command | Observed result |
| --- | --- |
| `make verify security lint-workflows` with Gitleaks, Semgrep, and Actionlint on PATH | 30 tests passed. No Gitleaks findings in the existing history or checkout, no Semgrep findings or scan errors, and workflow syntax valid. |
| `python3 -m unittest discover -s tests -p test_cli.py -v` in official Linux `python:3.12-alpine` | Nine CLI tests passed in a read-only kit mount. |
| `python3 -m unittest discover -s tests -p test_gates.py -v` | Seven gate tests passed. Real Gitleaks and Semgrep blocked synthetic findings. Git hooks blocked staged and outbound secrets, protected files and missing tools, and accepted clean changes. |
| `git diff --check` and staged whitespace checks in generated repositories | Passed. |
| `dev-kit integrations inspect` for Matt Pocock, pstack, agent-browser, and OpenAI | Pinned skill paths and license files resolved for all four sources. An isolated pstack install was idempotent and preserved customization. |
| OpenAI `quick_validate.py` on the three custom skills and generated `verify-app` | Four valid skill definitions. |

The CLI suite generates all four profiles, confirms dry-run and repeat initialization, protects a preexisting repo and changed files, and exercises upgrade, rollback, and interrupted-operation recovery. Independent review reproduced existing-repository ignore and verification gaps and a concurrent file-add overwrite. The fixes passed targeted rechecks.

## Generated full-stack application

The disposable project used `dev-kit init <directory> --profile fullstack --docker` and `git init -q`. PostgreSQL was tested in an additional generation with `--database postgres`.

| Command | Observed result |
| --- | --- |
| `make setup` | Installed locked Python and npm dependencies. |
| `make verify` | Ruff and Prettier formatting, Ruff and ESLint lint, mypy and TypeScript checks, one pytest unit test and three Vitest tests passed. |
| `make test-integration` and `make build` | Two API integration tests passed. Python distributions and the Vite production bundle built. |
| `make browser-setup` and `DEV_KIT_SCREENSHOTS=1 make test-e2e` | Four Chromium Playwright checks passed across desktop and phone, with local screenshots and server cleanup. |
| `BACKEND_PORT=38100 FRONTEND_PORT=35173 make dev` | UI returned HTML, direct and proxied API calls agreed, and Ctrl+C released both ports. |
| `make docker-config` | Compose configuration validated for backend, frontend, full-stack, and PostgreSQL variants. |
| `make docker-up` and `make docker-down` | The final three-container stack served the UI and direct and proxied API. PostgreSQL accepted `SELECT 1`, Nginx ran unprivileged, and services were cleaned up. |
| `make dependencies` | uv audited 30 packages with no findings. Both npm audits reported zero vulnerabilities. |
| `make security` | Gitleaks and Semgrep passed. Trivy 0.77.0 reported zero high or critical findings across the three final images. Trivy reported that Alpine 3.25 was newer than its end-of-life table and completed the OS scan. |

A fresh full-stack project with Docker and PostgreSQL also passed `make submission` end to end. The run supplied a synthetic local `POSTGRES_PASSWORD`.

Exploratory agent-browser 0.45.0 checks exercised retry, checked console errors and two successful API requests, captured a mobile screenshot, and closed the session. Its version-matched dogfood guidance was available.

## Skills and development clients

- `dev-kit eval compare --baseline <skill> --candidate <skill> --mock --trials 2 --blind` passed 6/6 trials for each variant with zero paired regressions. `dev-kit eval skill ambitious-objective --without-skill --mock` measured a 2/3 no-skill control and a 3/3 candidate. The control missed the expected skill-read proxy. These are synthetic harness results. Live model quality remains unmeasured.
- Standalone Codex CLI 0.172.0 discovered the three generated skills and three hook events through its local app-server. A separate no-model CLI test dispatched the prompt hook and rejected a fake credential with zero model usage. Direct hook protocol tests covered the corrective continuation and unresolved failure output.
- VS Code 1.150.0 with extension 26.1209.32027 was present. Its bundled Codex CLI 0.177.3 discovered the three skills and the generated task configuration resolved to `make verify`. Interactive extension hook execution remains unverified.
- T3 Code 0.1.9 served its local UI with HTTP 200 and accepted a disposable generated repository through `t3 project add`. Its server was shut down and temp state removed. Provider hook dispatch remains unverified.
- GitHub workflows passed local syntax checks. Hosted workflow execution and live model trials require repository setup. Optional GitHub Issues, Linear, and third-party plugin installation require separate user setup. See [integrations](integrations.md), [gates](gates.md), and [evaluation](evaluation.md).
