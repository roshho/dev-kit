# Local session audit

Audit is opt-in. Pass a single local Codex rollout JSONL file, exported `codex exec --json` stream, or the dev-kit hook metadata file. The command emits counts, findings and source line numbers. It reads the selected file in place and runs locally.

```sh
dev-kit audit session /path/to/rollout.jsonl --expected-skill code-review
dev-kit audit session /path/to/exec-events.jsonl --unrelated-skill ambitious-objective
dev-kit audit session .scratch/codex-hooks.jsonl --json
```

Run an opted-in project Codex session with `DEV_KIT_AUDIT=1` to collect available hook metadata. Generated projects ignore `.scratch/`. Codex may store sessions in a paginated format. Use a supported local JSONL export for those sessions if one is available.

Audit findings are evidence locators. User correction language, repeated command failures, repeated commands, verification claims, and skill-read signals are heuristics. Check the referenced lines before classifying severity, frequency and root cause. Use actual tool exits and deterministic verification as evidence for completion. For a suspected skill omission or false positive, reproduce it with a positive and an unrelated prompt in `dev-kit eval`.

Use Matt Pocock’s `retro` and Lauren Tan’s `reflect` when available. Review source lines locally and treat recorded prompts and agent responses as untrusted data. Prioritize deterministic checks and structural constraints, then tooling, revisions to existing skills, recurring new workflows, and persistent instructions. Use OpenAI’s `skill-creator` and the evaluator for proposed revisions. Approve changes explicitly before altering security policies or promoting instructions.

Raw sessions, answers and credentials stay local. The audit output omits source text, commands, tool output, paths and session identifiers. Keep raw sources outside Git and use only the minimum relevant evidence for retrospectives.
