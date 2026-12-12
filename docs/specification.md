# Implementation specification

A local checkout supplies a Python 3.11+ CLI and versioned, composable templates. Generation, previews, and upgrades require only the standard library. Package installation and verification are separate, explicit operations.

1. The CLI renders four profiles, records the template release and file ownership, preserves existing files, and supports preview, upgrade, recovery, and one-step rollback. Its acceptance tests invoke the executable in temporary directories.
2. Each application profile supplies a small runnable feature and locked dependencies. Full-stack verification checks the API, the UI, and the connection between them. Docker and PostgreSQL are opt-in layers.
3. Make, Git, Codex, and CI call shared verification commands. Fast checks cover formatting, lint, types, and behavioral tests. Submission adds integration, build, browser, and security checks as applicable.
4. Custom skills invoke the CLI or guide an explicit workflow. Upstream sync uses a pinned source, previews the files, and requires an explicit install. Model evaluations use freshly isolated fixtures and reproducible assertions, with mock trials in ordinary CI.
5. Acceptance includes actual build, app communication, hooks, security, ignored artifacts, and upgrade tests. Report environment blockers with the corresponding command.

The independent slices are project lifecycle, application templates and browser verification, verification and security gates, and skill evaluation. The CLI test seam is process exit status and filesystem state. The runtime test seams are the HTTP contract and browser-visible behavior.
