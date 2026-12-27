# Blueprint, in detail

The short version is the [README](../README.md). This page holds the rest. It describes `main`; a release can be behind it.

## What works today

- **Works:** the CLI's record commands. Create a record and place it in the tree, write and revise its units, show it as JSON or as text, and validate it. In a repository with records, the plugin tells Claude to change them only through the CLI, with the skill `/blueprint:records` to say how; the skill `/blueprint:init` sets up a repository's first records with you.
- **Not yet:** the skills design and sync, so nothing guides a design session or keeps the records true.
- **The plan:** phases, each a GitHub issue, on the [project board](https://github.com/orgs/workbench-agents/projects/1). 1.0.0, the first working version, ships when the phases planned before it are done; phases may still be added. There is no date.

## Install

Paste these into Claude Code:

```
/plugin marketplace add workbench-agents/workbench
/plugin install blueprint@workbench
```

- Runs on macOS and Linux, and needs [uv](https://docs.astral.sh/uv/). Windows is not supported.
- At the start of each session, the plugin says so when uv or git is missing or the system is not macOS or Linux, and says nothing when all is well.
- A repository pins the Blueprint release it uses in the section `[blueprint]` of `.workbench.toml`, the file the workbench's tools share, which `blueprint repo setup` (or the skill `/blueprint:init`) writes. The `blueprint` command runs that release there, whatever release of the plugin is installed; the skills and hooks are the installed plugin's ([#387](https://github.com/workbench-agents/blueprint/issues/387)). When a newer release is out, the session start says so, and Claude knows how to move the repository to it in a PR of its own.
- Installs the latest release, from the `release` branch. Today that is 0.14.0: the CLI, which ties units to their code and tests, finds the ones gone stale and reports how large a record is, the skills records and init, session-start notes that steer Claude to it for records and say when a newer release is out, and a note after each commit or push that names the stale units; no design or sync skill yet.

## With caliper

[caliper](https://github.com/workbench-agents/caliper), the tooling this repo runs on (issues, a board, commits, releases and a Python gate, for work with an AI agent), is in the same marketplace, [workbench](https://github.com/workbench-agents/workbench). A new project can start with both: install the two plugins, then start the repo as caliper's README says.

## The idea

- **A record is made of units.** Each decision, constraint or rejected approach is one numbered unit with its why. A record holds what was decided, never how the code works today, so it stays true when the code is rewritten.
- **The model judges; a CLI keeps the books.** Skills and agents will do the judgement with you. A deterministic CLI, which calls no model, checks, stores and places the units, so the format never depends on a model getting it right.
- **Records are tied to the code that proves them.** Blueprint has two skills, design and sync, and leaves writing the code to any workflow, which links each unit it implements to its code and tests; a check in the CLI finds the units whose code, tests, wording or cited units changed, and the plugin names them to Claude after each commit and push. In this repository that check also blocks the merge until none of them is stale. *(Planned: that check for a user's repository, in [#64](https://github.com/workbench-agents/blueprint/issues/64); sync, which is designed, in [#211](https://github.com/workbench-agents/blueprint/issues/211).)*

## What is in this repo

| Path | What it holds | Ships with the plugin |
| --- | --- | --- |
| [`plugin/`](../plugin/) | What a user installs: the manifest, the `blueprint` launcher and the CLI, a Python program | Yes |
| [`blueprint/`](../blueprint/) | Blueprint's own records: the system in [`blueprint/blueprint`](../blueprint/blueprint/), and one record for each component | No |
| [`.workbench.toml`](../.workbench.toml) | The settings of the workbench's tools: the releases of caliper, level and Blueprint this repo runs on, and caliper's settings. This repo's own records are kept with the Blueprint release named there; CI checks them with the CLI in the tree | No |
| [`.claude/rules/`](../.claude/rules/) | The repo's own rules for the agents working on it, each with its why and what enforces it; caliper's and level's come from their plugins | No |
| [`Makefile`](../Makefile), [`.githooks/`](../.githooks/), [`.github/`](../.github/), [`tests/`](../tests/) | The repo's tooling is [caliper](https://github.com/workbench-agents/caliper), at the version `.workbench.toml` pins, which the caliper plugin runs; `make setup` points git at the hooks; most of `.githooks/` and `.github/` is written by `caliper repo setup`. The tests | No |

- Read the records as text: `plugin/bin/blueprint record show blueprint --format text | jq -r .text` (needs [uv](https://docs.astral.sh/uv/) and [jq](https://jqlang.org/)).
- An agent that works on the repo starts from [`CLAUDE.md`](../CLAUDE.md); the caliper and level plugins load their rules, at the versions the repo pins.
