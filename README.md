<p align="center"><img src="assets/banner.svg" alt="Blueprint: a grid with two decisions locked in" width="280"></p>

# Blueprint

**Write the spec, keep it true: the model judges, a CLI keeps the books.**

> [!WARNING]
> **Work in progress, not ready for real work.** You can try recording decisions and linking them to code. The skill that keeps the records true to the code is new, the one that guides a design session does not exist yet, and a new version may break the records an earlier one wrote.

<div align="center">

[![Tests](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml?query=branch%3Amain) [![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Fbadges%2Fcoverage.json)](https://github.com/workbench-agents/blueprint/actions/workflows/tests.yml?query=branch%3Amain) [![Units implemented](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Fbadges%2Funits.json)](blueprint) [![Spec coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Fbadges%2Fspec.json)](blueprint) [![Release](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fworkbench-agents%2Fblueprint%2Frelease%2Fplugin%2F.claude-plugin%2Fplugin.json&query=%24.version&prefix=v&label=release&color=blue)](https://github.com/workbench-agents/blueprint/releases) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/workbench-agents/blueprint/badge)](https://scorecard.dev/viewer/?uri=github.com/workbench-agents/blueprint) [![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17510/badge)](https://www.bestpractices.dev/projects/17510)<br>
![macOS](https://img.shields.io/badge/macOS-supported-success?logo=apple) ![Linux](https://img.shields.io/badge/Linux-supported-success?logo=linux)<br>
[![License](https://img.shields.io/github/license/workbench-agents/blueprint)](LICENSE) [![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/dimalurie)

</div>

Blueprint is a Claude Code plugin that keeps your design decisions, and the reasons for them, in your repo next to the code. It tells Claude when the code behind a decision has changed.

## Try it

1. **Install the plugin.** Paste into [Claude Code](https://code.claude.com/docs/en/overview):

   ```
   /plugin marketplace add workbench-agents/workbench
   /plugin install blueprint@workbench
   ```

2. **Set up your repo.** Open it in Claude Code and run `/blueprint:init`. It walks you through every step.

3. **Record a decision.** "Record that we chose Postgres over SQLite, and why."

## What you get

- **A record for each part of your system**, in the folder `blueprint/`.
- **Each decision on its own**, as a numbered unit with its reason. Constraints and rejected approaches are units too.
- **Links from decisions to code and tests.** When the code changes, Claude is told which decisions to look at again.
- **A strict format**, checked by a command-line tool that calls no model.

Needs macOS or Linux, [uv](https://docs.astral.sh/uv/) and git. Works with Claude Code only.

## More

- [The commands, install notes, and what is in this repo](docs/details.md)
- [How Blueprint compares](docs/comparison.md) with Spec Kit, OpenSpec, BMAD-METHOD and Kiro, and who it is not for
- [The plan](https://github.com/orgs/workbench-agents/projects/1), as phases on the project board. There is no date for 1.0.0.
- [`AGENTS.md`](AGENTS.md), a briefing for an AI agent that looks at this repo for its user
- The other workbench tools: [caliper](https://github.com/workbench-agents/caliper) for issues, PRs and releases, [level](https://github.com/workbench-agents/level) for how the agent works with you.
- Proposals and bug reports are welcome as issues, pull requests are not: [CONTRIBUTING.md](CONTRIBUTING.md). Report a vulnerability privately: [SECURITY.md](SECURITY.md).

## Get in touch

Reading the design, trying the CLI, or thinking of using Blueprint? I'd like to hear what is clear, what is missing, and what you would need before you used it.

- Email: [dimalurie@gmail.com](mailto:dimalurie@gmail.com)
- LinkedIn: [dima-lurie](https://www.linkedin.com/in/dima-lurie/)
- X: [@DimaLurie](https://x.com/DimaLurie)
- Support: [buy me a coffee](https://buymeacoffee.com/dimalurie)

## License

Copyright 2026 Dima Lurie. Licensed under the [Apache License 2.0](LICENSE); a copy or a fork keeps the [NOTICE](NOTICE) file with it.
