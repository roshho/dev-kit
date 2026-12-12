# Runtime verification

The full-stack starter serves a health status over the same origin as the web page. In development, Vite forwards `/api` to FastAPI. The Docker profile uses an Nginx reverse proxy. The frontend-only starter reads a static sample status.

```sh
make setup
make dev
```

From a second terminal, check the web service at `http://127.0.0.1:5173/` and the API at `http://127.0.0.1:8000/docs`. In a full-stack project, both health URLs should return the same status.

```sh
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS http://127.0.0.1:5173/api/health
```

Set `BACKEND_PORT` and `FRONTEND_PORT` in the shell when the defaults are occupied, for example `BACKEND_PORT=8100 FRONTEND_PORT=5273 make dev`. The proxy follows the selected backend port. Stop the dev servers with Ctrl+C. The browser test suite starts and stops its own servers on ports 15173 and 18100. Free those ports before running it. The first Playwright run needs Chromium and its system dependencies.

```sh
make browser-setup
DEV_KIT_SCREENSHOTS=1 make test-e2e
```

On a fresh supported Linux CI image, run `DEV_KIT_BROWSER_DEPS=1 make browser-setup` to install Chromium and the system packages when the runner permits it.

The browser suite checks the live API, retry, mobile and desktop layout, loading, empty and failure states, and browser errors. Playwright stores failure traces and screenshots under `artifacts/browser/`. The screenshot flag captures successful desktop and phone runs there too. Keep artifacts local and use the asserted test results as evidence of behavior.

## Exploratory checks

Start the local application before opening an isolated agent-browser session. The installed CLI can show its bundled guidance with `agent-browser skills get core` and list specialized skills with `agent-browser skills list`. When that list includes dogfood, use `agent-browser skills get dogfood` for a structured exploratory pass.

```sh
mkdir -p artifacts/browser-exploration
agent-browser --session starter-check open http://127.0.0.1:5173/
agent-browser --session starter-check wait --text 'Starter API is healthy.'
agent-browser --session starter-check snapshot
agent-browser --session starter-check find role button click --name "Check again"
agent-browser --session starter-check console
agent-browser --session starter-check errors
agent-browser --session starter-check network requests --filter /api/health
agent-browser --session starter-check set viewport 390 844
agent-browser --session starter-check screenshot artifacts/browser-exploration/phone.png
agent-browser --session starter-check close
```

Record the URL, viewport, exact steps, expected and actual behavior, and relevant console or request errors for any finding. Put private evidence in the ignored `artifacts/` directory and add a regression test when you can capture the defect deterministically. The full-stack starter's `docs/feature-map.json` records the flows and expected results used to maintain an application-specific verification skill.

## Containers and database

With the Docker option enabled, run `make docker-up` and `make docker-down`. The containers bind to loopback by default. `BACKEND_PORT` and `FRONTEND_PORT` change the published ports. Build-time base images use immutable digests and application dependencies come from their lockfiles.

With PostgreSQL selected, set `POSTGRES_PASSWORD` in a local ignored `.env` or in the shell before `make docker-up`, `make security`, or `make submission`. Compose defaults `POSTGRES_DB` and `POSTGRES_USER` to `app`. The backend receives standard libpq connection variables, and Compose waits until PostgreSQL accepts connections. The starter health endpoint reports the API process status. Add database queries and a readiness check when the application needs persistence.
