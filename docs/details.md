# Blueprint, in detail

The [README](../README.md) says what Blueprint is, what works today and what does not yet. This page holds the notes on installing it, its commands, and what is in this repo.

## Install

Paste these into Claude Code:

```
/plugin marketplace add workbench-agents/workbench
/plugin install blueprint@workbench
```

- Runs on macOS and Linux, and needs [uv](https://docs.astral.sh/uv/). Windows is not supported.
- At the start of each session, the plugin says so when uv or git is missing or the system is not macOS or Linux, and says nothing when all is well.
- A repository pins the Blueprint release it uses in the section `[blueprint]` of `.workbench.toml`, the file the workbench's tools share, which `blueprint repo setup` (or the skill `/blueprint:init`) writes. The `blueprint` command runs that release there, whatever release of the plugin is installed; what the skills say to do comes from that release too, while the hooks, the skill `/blueprint:init` and the line that tells Claude when to use a skill are the installed plugin's. When a newer release is out, the session start says so, and Claude knows how to move the repository to it in a PR of its own.
- Before Claude reads or edits a file, the plugin shows it the units linked to that file's code, each once in a session. It blocks nothing.
- `blueprint coverage show` counts the files a repository names in the table `[blueprint.coverage]` of `.workbench.toml`: `code`, and when wanted `tests` and `leave_out`, each a list of files, folders or git patterns such as `*_test.go`. Every line that is not blank counts. The repository has to pin a release that has the command: an older one refuses the table.
- `blueprint verify try` breaks the code on purpose and runs the tests, in a throwaway copy of the repository with an empty home folder. A repository says how its tests run in the table `[blueprint.verify]` of `.workbench.toml`: `test`, the command that runs the tests named after it, such as `uv run pytest -q`, and, when a fresh clone needs it, `setup`, the command that installs what they use, such as `uv sync`. Broken code finds nothing of yours through the copy, the home folder or the environment. It is no sandbox: code that names one of your folders in full still reaches it. Without the table, the skill verify judges by reading alone.
- The plugin installs from the `release` branch, which holds the latest release; what each release changed is in its [notes](https://github.com/workbench-agents/blueprint/releases).

## The commands

A record is made of units: each decision, constraint or rejected approach is one numbered unit, with its reason.

| You run | You get |
|---|---|
| `blueprint tree init` | The top record of the tree. |
| `blueprint record create` | A record beneath it, for one part of the system. |
| `blueprint unit create` | A new unit in a record, its number filled in. |
| `blueprint unit revise` | A unit overwritten, its id kept. |
| `blueprint unit link` | A unit tied to the lines of code and tests that carry it out, checked and fingerprinted. |
| `blueprint sync judge` | Each judged unit with its verdict, linked when it is in step, and the table for the pull request. `blueprint sync schema` returns the form. |
| `blueprint verify show` | The linked units that wait for a verifier and those with a claim no test proves, or each waiting unit of a record with the text of its code and tests. |
| `blueprint verify try` | For each break you name, whether the tests fail because of it. |
| `blueprint verify judge` | Each judged link with its verdict, the proven units recorded as verified and the claims no test proves kept. `blueprint verify schema` returns the form. |
| `blueprint links check` | Every unit whose code, tests or cited units changed since it was linked, why, and the commit to look from; and the units never linked, those of a system apart. |
| `blueprint links show` | The units linked to the code in one file, each with its title and statement. |
| `blueprint coverage show` | How much of the code the units cover, and of the tests, in all and by file. |
| `blueprint coverage gaps` | The stretches of code no unit covers, or with `--since` those a branch changed. |
| `blueprint badge show` | The badges for a README, as SVG: how many units are planned, implemented, verified and stale, and the share of the code and tests they cover. |
| `blueprint badge setup` | The GitHub workflow that updates the badges on each merge to the default branch, and the lines that show them in the README. |
| `blueprint ci setup` | The GitHub workflow that fails a pull request when a record is invalid or a unit is stale. |
| `blueprint unit remove` | Units no longer wanted, deleted in one call. |
| `blueprint record show` | A record, as JSON or as text; with `--titles`, only the number and title of each unit. |
| `blueprint record validate` | What is wrong, in one record or in all of them. |
| `blueprint record remove` | A record no longer wanted, deleted; git keeps its history. |

Input is JSON on standard input, or for a judgement in a file named with `--from`, and every reply is JSON. `blueprint status show` says what can be done now.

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
