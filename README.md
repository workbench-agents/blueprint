<p align="center"><img src="assets/banner.svg" alt="Blueprint: a grid with two decisions locked in" width="280"></p>

# Blueprint

**Write the spec, keep it true: the model judges, a CLI keeps the books.**

> [!WARNING]
> **Work in progress.** The design and sync skills, the part that guides a design session and keeps records true, do not exist yet. Today you get the record commands and two skills.

<div align="center">

[![Tests](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml?query=branch%3Amain) [![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Fbadges%2Fcoverage.json)](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml?query=branch%3Amain) [![Units implemented](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Fbadges%2Funits.json)](blueprint) [![Release](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Frelease%2Fplugin%2F.claude-plugin%2Fplugin.json&query=%24.version&prefix=v&label=release&color=blue)](https://github.com/workbench-agents/blueprint/releases) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/workbench-agents/blueprint/badge)](https://scorecard.dev/viewer/?uri=github.com/workbench-agents/blueprint) [![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17510/badge)](https://www.bestpractices.dev/projects/17510)<br>
![macOS](https://img.shields.io/badge/macOS-supported-success?logo=apple) ![Linux](https://img.shields.io/badge/Linux-supported-success?logo=linux)<br>
[![License](https://img.shields.io/github/license/workbench-agents/blueprint)](LICENSE) [![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/dimalurie)

</div>

## Try it

1. **Install the plugin.** Paste into Claude Code:

   ```
   /plugin marketplace add workbench-agents/workbench
   /plugin install blueprint@workbench
   ```

2. **Set up your repo.** Open it in Claude Code and run:

   ```
   /blueprint:init
   ```

   It walks you through each step: the release the repo runs on, the top record, and a record for each part of your system.

3. **Record a decision.** "Record that we chose Postgres over SQLite, and why."

You now have:

- **A tree of records** in `blueprint/`: one for the system, one for each part of it.
- **Units.** Each decision, constraint or rejected approach is one numbered unit, with its why.
- **A strict CLI.** It refuses a unit that does not fit, and calls no model.
- **A pinned release** in `.blueprint.toml`, so the format does not move under you.
- **A Claude that knows the rule**: records change only through the `blueprint` command.

Needs macOS or Linux, [uv](https://docs.astral.sh/uv/) and git. Built for [Claude Code](https://code.claude.com/docs/en/overview) only.

## The commands

| You run | You get |
|---|---|
| `blueprint tree init` | The top record of the tree. |
| `blueprint record create` | A record beneath it, for one part of the system. |
| `blueprint unit create` | A new unit in a record, its number filled in. |
| `blueprint unit revise` | A unit overwritten, its id kept. |
| `blueprint unit link` | A unit tied to the lines of code and tests that carry it out, checked and fingerprinted. |
| `blueprint links check` | Every unit whose code, tests or cited units changed since it was linked, why, and the commit to look from. |
| `blueprint unit remove` | Units no longer wanted, deleted in one call. |
| `blueprint record show` | A record, as JSON or as text. |
| `blueprint record validate` | What is wrong, in one record or in all of them. |
| `blueprint record remove` | A record no longer wanted, deleted; git keeps its history. |

Input is JSON on standard input, and every reply is JSON. `blueprint status show` says what can be done now.

## The idea

- **Decisions, not descriptions.** A record holds what was decided and why, never how the code works today. It stays true when the code is rewritten.
- **The model judges, a CLI keeps the books.** The CLI checks, stores and places the units. The format never depends on a model getting it right.
- **One way to do it.** Three kinds of unit, a closed list of topics, length limits. Blueprint is opinionated.
- **The spec, not the code.** Blueprint writes the spec and keeps it true. Writing the code is left to any workflow, which links the units it implements.
- **Records tied to the code that proves them.** Each unit links to its code and tests, and `links check` finds the units gone stale. The plugin names them to Claude after each commit and push, and in this repository a stale unit blocks the merge. Planned: that check for your repository too.

## Not yet

- The skills design and sync, so nothing guides a design session or keeps the records in step with the code.
- The plan is phases on the [project board](https://github.com/orgs/workbench-agents/projects/1). 1.0.0 ships when the phases planned before it are done. There is no date.

## More

- [How Blueprint compares](docs/comparison.md) with Spec Kit, OpenSpec, BMAD-METHOD and Kiro, and who it is not for
- [Install notes, and what is in this repo](docs/details.md)
- [`AGENTS.md`](AGENTS.md), a briefing for an AI agent that looks at this repo for its user
- [caliper](https://github.com/workbench-agents/caliper), the tooling this repo runs on, is in the same marketplace, [workbench](https://github.com/workbench-agents/workbench).
- Proposals and bug reports are welcome as issues, pull requests are not: [CONTRIBUTING.md](CONTRIBUTING.md). Report a vulnerability privately: [SECURITY.md](SECURITY.md).

## Get in touch

Reading the design, trying the CLI, or thinking of using Blueprint? I'd like to hear what is clear, what is missing, and what you would need before you used it.

- Email: [dimalurie@gmail.com](mailto:dimalurie@gmail.com)
- LinkedIn: [dima-lurie](https://www.linkedin.com/in/dima-lurie/)
- X: [@DimaLurie](https://x.com/DimaLurie)
- Support: [buy me a coffee](https://buymeacoffee.com/dimalurie)

## License

Copyright 2026 Dima Lurie. Licensed under the [Apache License 2.0](LICENSE); a copy or a fork keeps the [NOTICE](NOTICE) file with it.
