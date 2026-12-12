# Development

This project uses the dev-kit **{{PROFILE}}** profile. The release and enabled options are recorded in `.dev-kit/manifest.json`.

```sh
git init                     # only if this is a new Git repository
dev-kit doctor
make setup                   # install application dependencies
make hooks                   # enable reviewed local Git hooks
make verify
make dev
```

For backend projects, the default local API is http://127.0.0.1:8000/api/health. For frontend projects, open http://127.0.0.1:5173. Full-stack projects serve the API through the frontend at `/api/`. The minimal profile supplies checks and documentation for a project without an application runtime.

Run `make build`, `make test-integration`, `make test-e2e`, or `make security` individually. `make submission` runs every applicable submission check. If Docker was enabled, use `make docker-up` and `make docker-down`. See [architecture](ARCHITECTURE.md) and the [local issue convention](docs/agents/issue-tracker.md).

Keep local tickets under `.scratch/` and runtime evidence under `artifacts/`. Copy `.env.example` to an ignored `.env` where applicable. Install project-specific optional skills only after reviewing the versioned source.
