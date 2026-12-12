# Optional upstream integrations

`dev-kit integrations list` prints official source repositories and pinned commits. Use an already installed official distribution when it provides the skills you need. For a project-local snapshot, inspect the exact revision, review each instruction and script you intend to enable, then install explicitly.

```sh
dev-kit integrations inspect matt implement-spec
dev-kit integrations install matt implement-spec --reviewed --dry-run
dev-kit integrations install matt implement-spec --reviewed
```

Run the commands from the receiving project or pass `--directory` when installing. Installation reads Git objects into a temporary directory and installs the selected skill, license, and provenance receipt under `.agents/skills/`. It never executes upstream code. Re-run inspection and installation with the same full `--revision` to synchronize to a reviewed commit. Customized files and preexisting skills are preserved. Review dependencies on sibling skills and runtime-specific APIs before using a snapshot.

| Project | Default pin | Official distribution and compatibility |
| --- | --- | --- |
| [Matt Pocock's skills](https://github.com/mattpocock/skills) | `8497ce434abe59d36dc159ef47d46b4f84912c4f` | Codex marketplace and project-local skills. Installed Codex package inspected at 1.2.3. Upstream contains `implement-spec` and `retro` even when a local distribution lacks them. |
| [Lauren Tan's pstack](https://github.com/cursor/plugins/tree/main/pstack) | `c6a1d764ee9eb0308ee099e17c04e566c76128b9` | Cursor plugin upstream. Use the installed Codex port where available, inspected at 0.2.0. Selected Markdown skills can be inspected individually. Cursor agent, automation, hook, and config manifests are runtime-specific. |
| [Vercel agent-browser](https://github.com/vercel-labs/agent-browser) | `8e9f220d597179f9176e1b0c99f569fd2ef40f8e` | Official CLI and discovery skill. Installed CLI 0.45.0 exposes `core` and `dogfood` through its version-matched skill commands. |
| [OpenAI skills](https://github.com/openai/skills) | `49f948faa9258a0c61caceaf225e179651397431` | Codex ships system skills including `skill-creator`. Use `$skill-installer` for curated skills or the project-local pinned installer when needed. |

### Optional official installation

After reviewing the source and scope, install Matt's Codex distribution using the upstream commands.

```sh
codex plugin marketplace add mattpocock/skills
codex plugin add mattpocock-skills@mattpocock
```

Install agent-browser using its [official installation guide](https://agent-browser.dev/installation). Run `agent-browser install` to provision a local browser, then `agent-browser skills list`. Use runtime-specific skills only where their prerequisites are available. For pstack, use `architect` from the Codex port or inspect the source with `dev-kit integrations inspect pstack architect`. The generated feature-map and verification command cover the portable part of `create-verification-skill` and `maintain-verification-skill`.

### Trackers

Generated `docs/agents/issue-tracker.md` and `triage-labels.md` set up local Markdown for Matt's engineering skills. For a team project, edit the tracker document after configuring GitHub access through `gh` or explicitly connecting an approved Linear integration. Define the target team and project before publishing.
