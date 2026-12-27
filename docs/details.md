# Blueprint, in detail

The [README](../README.md) says what Blueprint is, what works today and what does not yet. This page holds the notes on installing it, and what is in this repo.

## Install

Paste these into Claude Code:

```
/plugin marketplace add workbench-agents/workbench
/plugin install blueprint@workbench
```

- Runs on macOS and Linux, and needs [uv](https://docs.astral.sh/uv/). Windows is not supported.
- At the start of each session, the plugin says so when uv or git is missing or the system is not macOS or Linux, and says nothing when all is well.
- A repository pins the Blueprint release it uses in the section `[blueprint]` of `.workbench.toml`, the file the workbench's tools share, which `blueprint repo setup` (or the skill `/blueprint:init`) writes. The `blueprint` command runs that release there, whatever release of the plugin is installed; the skills and hooks are the installed plugin's ([#387](https://github.com/workbench-agents/blueprint/issues/387)). When a newer release is out, the session start says so, and Claude knows how to move the repository to it in a PR of its own.
- The plugin installs from the `release` branch, which holds the latest release; what each release changed is in its [notes](https://github.com/workbench-agents/blueprint/releases).

## With caliper

[caliper](https://github.com/workbench-agents/caliper), the tooling this repo runs on (issues, a board, commits, releases and a Python gate, for work with an AI agent), is in the same marketplace, [workbench](https://github.com/workbench-agents/workbench). A new project can start with both: install the two plugins, then start the repo as caliper's README says.

## What is in this repo

| Path | What it holds | Ships with the plugin |
| --- | --- | --- |
| [`plugin/`](../plugin/) | What a user installs: the manifest, the `blueprint` launcher, the CLI (a Python program), the hooks and the skills | Yes |
| [`blueprint/`](../blueprint/) | Blueprint's own records: the system in [`blueprint/blueprint`](../blueprint/blueprint/), and one record for each component | No |
| [`.workbench.toml`](../.workbench.toml) | The settings of the workbench's tools: the releases of caliper, level and Blueprint this repo runs on, and caliper's settings. This repo's own records are kept with the Blueprint release named there; CI checks them with the CLI in the tree | No |
| [`.claude/rules/`](../.claude/rules/) | The repo's own rules for the agents working on it, each with its why and what enforces it; caliper's and level's come from their plugins | No |
| [`.githooks/`](../.githooks/), [`.github/`](../.github/), [`tests/`](../tests/) | The repo's tooling is [caliper](https://github.com/workbench-agents/caliper), at the version `.workbench.toml` pins, which the caliper plugin runs; `caliper repo setup` writes most of `.githooks/` and `.github/`, and points git at the hooks. The tests | No |

- Read the records as text: `plugin/bin/blueprint record show blueprint --format text | jq -r .text` (needs [uv](https://docs.astral.sh/uv/) and [jq](https://jqlang.org/)).
- An agent that works on the repo starts from [`CLAUDE.md`](../CLAUDE.md); the caliper and level plugins load their rules, at the versions the repo pins.
