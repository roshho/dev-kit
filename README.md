# dev-kit

A reusable development harness for Codex, VS Code, and T3 Code. It generates projects from local templates and gives developers, Git hooks, and CI the same verification commands.

## Install and initialize

Use Python 3.11 or later on macOS or Linux. From this checkout, run `./bin/dev-kit` directly or add the checkout's `bin` directory to your PATH.

```sh
export PATH="$PWD/bin:$PATH"   # from the dev-kit checkout
dev-kit --help

dev-kit init my-project --profile fullstack --dry-run
dev-kit init my-project --profile fullstack
cd my-project
git init
dev-kit doctor
make setup
make verify
make dev
```

Add the same absolute `bin` directory to your shell startup file if you want the command in new terminals. `make setup` installs project dependencies and needs network access on a cold cache. `dev-kit init` uses the checkout and works offline.

| Profile | Generated application |
| --- | --- |
| `minimal` | Workflow, security checks, and docs |
| `backend` | FastAPI with an example health endpoint |
| `frontend` | React, TypeScript, Vite, and a static health example |
| `fullstack` | React and FastAPI connected through `/api/`, with Playwright checks |

```sh
dev-kit init . --profile backend --preview
dev-kit init my-service --profile backend --docker --database postgres
dev-kit init my-site --profile frontend
dev-kit init my-notes --profile minimal
```

The default profile is `minimal`. Docker is optional for application profiles. PostgreSQL requires Docker and a backend. For an existing repository, preview first and review the files reported as preserved. Existing Makefiles and configuration may need explicit integration. `dev-kit check` runs the generated verification script directly and reports missing ignore rules before running.

## Verify and develop

```sh
make verify           # fast baseline
make hooks            # opt in to the reviewed repository's Git hooks
make test-integration
make browser-setup    # full-stack Playwright browser installation
make test-e2e
make security
dev-kit check --full  # runs the same checks as make submission
```

Other targets include `dev`, `build`, `format`, `format-check`, `lint`, `typecheck`, `test`, `docker-config`, `docker-up`, `docker-down`, and `clean`. Verification exits nonzero on failed or unavailable mandatory checks. `dev-kit doctor` gives tool-specific installation guidance. Generated projects use local evidence under `artifacts/` and local tickets under `.scratch/`.

## Upgrade a generated project

After updating your kit checkout to a newer release, run these from the generated project.

```sh
dev-kit update --dry-run
dev-kit update
dev-kit update --rollback --dry-run
dev-kit update --rollback
```

The kit tracks its version and managed file signatures in `.dev-kit/manifest.json`. Keep the manifest in Git. An upgrade stops on overlapping local changes. Review the named files and retain your changes before restoring or merging the corresponding template content. Use `dev-kit update --recover` if an operation was interrupted. Rollback information is local and covers the last successful upgrade from that checkout's project directory.

## Skills, editors, and maintenance

- [Development workflow and editor compatibility](WORKFLOW.md)
- [Optional upstream integrations and pinned revisions](docs/integrations.md)
- [Verification, Git hooks, and CI](docs/gates.md)
- [Runtime verification and containers](docs/runtime.md)
- [Skill evaluation](docs/evaluation.md) and [local session auditing](docs/auditing.md)
- [Dev-kit architecture](ARCHITECTURE.md), [implementation specification](docs/specification.md), and [verification record](docs/verification.md)

Generated projects already expose all three custom skills to Codex. To invoke `$init-project` from any directory, optionally link the skill from the kit checkout into your Codex user skill directory.

```sh
# Run from the dev-kit checkout.
mkdir -p "$HOME/.agents/skills"
dev_kit_skill="$HOME/.agents/skills/init-project"
if [ ! -e "$dev_kit_skill" ] && [ ! -L "$dev_kit_skill" ]; then
  ln -s "$PWD/skills/init-project" "$dev_kit_skill"
fi
```

[Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

At the kit root, run `make verify` for the infrastructure tests and `make security` for scanners. These checks do not need a model account.
