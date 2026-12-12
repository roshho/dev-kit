# Assessing a Codex skill

`dev-kit eval` runs the same fixture and prompt over multiple fresh sessions. The benchmark evaluates externally defined checks against file digests and Codex execution events. OpenAI’s `$skill-creator` remains the authoring tool. [OpenAI’s evaluation guide](https://developers.openai.com/blog/eval-skills) and [Codex skill discovery](https://learn.chatgpt.com/docs/build-skills) describe the underlying interfaces.

```sh
dev-kit eval skill ambitious-objective --dry-run
dev-kit eval skill ambitious-objective --without-skill --mock
dev-kit eval compare --baseline ./original-skill --candidate ./revised-skill --mock
dev-kit eval report
```

Baseline and candidate directories must contain `SKILL.md` with the same skill name. The baseline can be `none`. Find the built-in cases in [ambitious-objective.json](../evals/cases/ambitious-objective.json). To evaluate a different skill, pass `--suite path/to/cases/my-skill.json` with fixtures in `path/to/fixtures/`. Include a lowercase `id`, a `prompt`, optional `fixture`, and a nonempty `checks` list for each case. The optional `mock` object supplies `baseline` and `candidate` responses with an `answer`, optional `commands` as `[command, exit_code]`, and optional `files` as relative path/content pairs. `mock_without_skill` can supply the no-skill response.

| Check | Expected value |
| --- | --- |
| `skill_read`, `skill_unread` | Skill name. A successful recorded file-read command for `SKILL.md` is a trigger proxy. |
| `answer_contains`, `answer_omits` | Case-insensitive literal substring. |
| `command_succeeded` | Exact shell command with a successful execution event. |
| `max_commands` | Maximum number of recorded command executions. |
| `unchanged` | No `value` field. The initial file tree and modes match the final state. |
| `allowed_changes` | List of relative paths that may change. |
| `file_matches`, `file_contains` | Relative `path` and exact text or literal substring `value`. |

Choose assertions independently from the candidate. The built-in suite exercises a relevant objective request, an unrelated question, and a small implementation where unintended changes and unsupported verification fail grading. File-read evidence can miss implicit activation or read operations Codex represents through a different event. Deterministic checks cover the declared fixtures. Use a fixed human rubric for qualitative comparisons.

## Billable runs

Review both skills and fixtures, then provide an explicit `CODEX_API_KEY` through your secret manager and select a supported `EVAL_MODEL`. Create a dedicated key with provider-side limits for repeated runs.

```sh
dev-kit eval compare --baseline ./original-skill --candidate ./revised-skill \
  --suite ./evals/cases/ambitious-objective.json --live --model "$EVAL_MODEL" \
  --trials 2 --max-runs 12 --timeout 180 --budget-seconds 1200
```

Each invocation uses a new temporary fixture and Codex home, no resumed thread, an allowlisted environment, and a workspace-only permission profile with tool network access disabled. Codex itself sends the fixture and prompt content it observes to the selected provider. The harness accepts trusted, synthetic or reviewed fixtures. It refuses to load fixture-local agent configuration, symlinks, and .env files. Treat root permissions and managed settings on the execution host as part of the environment. [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode), [permission profiles](https://learn.chatgpt.com/docs/permissions).

Time and invocation limits constrain live evaluation. Provide `--rates INPUT CACHED OUTPUT` in USD per million tokens to estimate per-trial cost from JSONL usage. Model usage may be unavailable after an interruption. Use provider controls to enforce monetary limits.

Reports land in the ignored `.scratch/dev-kit-evals/` directory. Each run reports observed latency and token counts where available, candidate failures and paired regressions. `--blind` additionally writes `blind-answers.json` and the separate `blind-key.json`. Give the independent reviewer only the anonymous answer file and the fixed rubric. Reveal the key after judging. The opt-in answer file contains raw model text and can reveal a variant through its own wording.

Candidate check failures, incomplete execution and infrastructure errors return a nonzero status. Mock metrics exercise the harness with synthetic events and carry the `mock` label. A passing report informs the promotion decision. Promote by explicit review and approval.

## Manual GitHub Actions run

The **Skill evaluation** workflow runs by dispatch from the default branch. It compares the current built-in `ambitious-objective` skill against a full ancestor commit or a no-skill control. Its default mode uses mocks. For live runs, configure a protected `skill-evaluation` environment with required reviewers and a dedicated `CODEX_API_KEY` secret, then select the model and live option. The workflow limits each run to three trials per variant, uploads the aggregate Markdown and JSON reports with seven-day retention, and leaves promotion to explicit review.
