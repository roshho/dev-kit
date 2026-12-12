# Development workflow

## New project

1. Run `dev-kit init <directory> --profile <profile> --dry-run`, then initialize, or invoke `init-project`. Review preserved files. Short projects use Markdown issues in `.scratch/<feature>/`.
2. Invoke `ambitious-objective` when a stronger measurable goal is warranted. Approve the rewritten objective before implementation.
3. Use Matt Pocock's `grill-with-docs` for consequential requirements. Use pstack's `architect` or Matt's `codebase-design` when interfaces, responsibilities, or ownership need design work.
4. Use `to-spec` to record the agreed outcome. Use `to-tickets` when multiple independently verifiable slices exist.
5. Use `implement` for sequential delivery or `implement-spec` when the ticket graph supports parallel work and the runtime supports subagents. Apply `tdd` through implementation, starting with a behavioral check at a public interface.
6. Maintain the feature map and generate its verification skill with `dev-kit verification --write`. Run Playwright for repeatable checks and use agent-browser with its `dogfood` guidance for exploratory visits. See [runtime verification](docs/runtime.md).
7. Use `diagnosing-bugs` when a quick reproduction and fix are insufficient. Use `code-review` for independent standards and spec review. Run `make verify` and `make submission` before shipping, and commit and push only when authorized.
8. Use Matt's `retro` to inspect recurring workflow friction and pstack's `reflect` to capture a proven workflow improvement when the installed version supports it. Use OpenAI's `skill-creator` for justified edits and `skill-evaluator` to measure their effect.

## Subsequent changes

| Change | Workflow |
| --- | --- |
| Small change | Implement and verify |
| Substantial feature | Align requirements, write a spec, split tickets if helpful, implement and verify |
| Bug | Reproduce, diagnose, add a regression test, fix and verify |
| Performance | Agree on an ambitious objective, measure a baseline, implement and benchmark |
| Refactor | Review the design, preserve observable behavior, work incrementally and verify |

Match the workflow to the task. Agent reports and screenshots complement the output of independent checks.

## Editors and runtimes

- **Codex CLI.** Project skills live in `.agents/skills/`. Review and approve project hooks in Codex before relying on them. `make verify` also works in a normal terminal. [Codex skills](https://learn.chatgpt.com/docs/build-skills) · [Codex hooks](https://learn.chatgpt.com/docs/hooks)
- **VS Code.** Open the generated folder and run **Tasks: Run Task → Verify project** or run Make in the terminal. The Codex extension can use workspace skills. Verify hook trust and hook behavior with the version your extension actually uses. [Codex IDE extension](https://learn.chatgpt.com/docs/ide)
- **T3 Code.** Open the project and select the Codex provider to use its app-server. Run Make in the project terminal and enable Git hooks after reviewing them. Check the version and capabilities of the configured provider before relying on automatic hooks. [T3 Codex provider source](https://github.com/pingdotgg/t3code/blob/main/apps/server/src/provider/CodexProvider.ts)

See [upstream integrations](docs/integrations.md) for exact skill names, installed versions, and setup.
