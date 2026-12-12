# Architecture

## Project lifecycle

`bin/dev-kit` runs the standard-library Python package in `src/devkit/`. `project.py` owns template selection, file signatures, and project transactions. `cli.py` owns arguments and dispatch. `integrations.py` fetches pinned Git objects and `verification.py` turns a feature map into a local skill. Evaluation and audit are separate commands.

Layers compose from `templates/base` through the selected application layers. Full-stack adds browser fixtures and the live feature map. Docker adds per-service image assets and a profile-specific Compose file. PostgreSQL adds a Compose overlay. The renderer rejects duplicate destination paths and symlinks. `skills/` is the source for the three generated custom skills.

The tracked `.dev-kit/manifest.json` records the profile and the bytes and mode signatures of files the kit owns. Existing files keep their original ownership. A newer kit release updates owned files only if they match the previous installed version or already match the new one. Overlapping edits fail before writes. Unmanaged collisions are reported and preserved. Preview does not create directories or state.

Writes use atomic replacement per file with a local write-ahead journal under `.dev-kit/`. Concurrent kit operations lock the project directory. `update --recover` restores an interrupted operation only when affected files still match one of its recorded states. `update --rollback` restores the last local upgrade after checking for edits. The journal and rollback data are ignored. Use these commands only in projects and checkouts you trust.

## Project verification

Generated Make targets call `scripts/dev_checks.py` for project-aware checks. Git hooks and Codex hooks call the same checks where their scope permits. GitHub Actions independently run engineering, security, browser, and container jobs with pinned action revisions. Platform-specific integrations can fall back to Make and Git.

`make verify` is the fast baseline. `make submission` adds the applicable integration tests, production build, browser checks, and security scans. Unit and CLI acceptance tests operate through application, command-line, and filesystem behavior.

## Evaluation and auditing

An evaluation creates fresh, equivalent fixtures for each run. The kit computes assertions against expected behavior and records machine-readable results and a local Markdown report. Mock trials run in CI. Live evaluation requires explicit credentials and budgets. Auditing reads a selected existing transcript locally and reports evidence without maintaining a transcript database.

## Design choices

A Git template checkout would couple generation to repository history and make profile composition and customized-file upgrades difficult. Versioned local layers and a small ownership manifest keep generation offline and expose conflicts to the caller. Shared verification scripts keep editor and agent instructions short while preserving one set of checks.
