# How Blueprint compares

Blueprint beside four well-known tools for spec-driven development, as their own docs described them on 2026-12-04. Tools change, so check a tool's docs before you rely on a cell. An AI agent looking at this repo for its user has its own briefing, [`AGENTS.md`](../AGENTS.md).

### Blueprint today and planned

| | Today | Planned |
| --- | --- | --- |
| **The record's format** | The CLI stores units and records, and refuses a unit that does not fit. It reports the topics a record has not covered. No model is involved. | No change |
| **Code against the record** | The CLI keeps the links from each unit to its code and tests, and reports a unit stale when its code, a test, the unit itself or a unit it cites changes. The plugin names the stale units to Claude after each commit and push. Whether a unit still holds is judged with the skill sync, and whether its links are right with the skill verify. | A check that blocks a pull request with a stale unit, for a user's repository ([#64](https://github.com/workbench-agents/blueprint/issues/64)); this repo has one already. Sync judges each unit the check reports. Writing and testing the code is left to the user's own workflow. |
| **Sync after a change** | The skill sync links the units not linked yet, judges each unit the CLI's check reports stale, links again what still holds, and raises the rest with the user. | A judge for the new wording of a unit, and revisions made without the user ([#58](https://github.com/workbench-agents/blueprint/issues/58)). |

### The four tools

| Tool | What it is | Does well | The better fit when you want |
| --- | --- | --- | --- |
| [GitHub Spec Kit](https://github.com/github/spec-kit) | An open-source toolkit: a CLI and commands for over 40 coding agents, Claude Code among them | A full feature workflow, from spec to plan, tasks and code, that a team can adapt | A spec workflow that works today, with many agents, shaped to your own process |
| [OpenSpec](https://github.com/Fission-AI/OpenSpec) | A CLI with skills for over 40 tools, Claude Code among them | A light layer: specs hold the current requirements, and a change folder merges into them on archive | A light spec layer that works today, or one plan shared across several repositories (its Stores, in beta) |
| [BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD) | Specialist agents, as skills, for analysis, product, UX, architecture and development | The whole effort, from an idea to built and verified code | Agents that take an idea through product, UX and architecture to stories and code |
| [Kiro](https://kiro.dev) | An agentic development platform from Amazon: an IDE, a CLI and a web app | Specs with requirements, design and tasks; in the IDE, code tested against the requirements it can test | One product that takes a spec to code and tests the code against it today |

### How each checks

| Tool | The spec is checked by | Code is checked against the spec by | Starts from a version-control change | Direction |
| --- | --- | --- | --- | --- |
| Spec Kit | The model | The model | No | Spec to code; reconciling the spec is manual |
| OpenSpec | The CLI | The model, advisory | A change folder | Change to spec on archive; code to spec by editing |
| BMAD-METHOD | A script | Model reviewers, on the diff | Yes, the diff since the build began | Code against the plan; a flaw in the plan amends it |
| Kiro | Its requirements analysis | Generated property tests, optional; in its Crew task runner, an independent reviewer of each step's git diff | Per step, in the Crew task runner | Requirements to tasks, and tasks marked done from the codebase; a failing test can change the code or the spec |
| **Blueprint** | The CLI, no model | The CLI reports a stale unit (today); the model judges it in sync (today) | Planned | Planned: both ways |

None of the four, as their docs describe them, has in its core a sync that starts from a version-control change and runs both ways; that is what Blueprint's sync skill is meant to be. The closest pieces elsewhere: BMAD's build review; [Spec Kit Canon](https://github.com/maximiliamus/spec-kit-canon), a community extension for Spec Kit; and, outside spec-driven development, [Tracey](https://github.com/bearcove/tracey) and [Duvet](https://github.com/awslabs/duvet).

### Blueprint is opinionated

- **One way to record a decision:** a unit of one of three kinds (decision, constraint, rejected approach), each with a why, within length limits, under a closed list of topics.
- **Decisions only:** a record never describes how the code works, and holds only the current state; git holds the history.
- **A fixed method for the spec, none for the code:** three skills, design, sync and verify; how the code is written is left to the user's own workflow.
- **A strict CLI:** it refuses a unit that does not fit, rather than storing it with a warning.
- **Claude Code only,** on macOS and Linux.

It is not for you if you want your own spec format or process, another agent or Windows, planning of product, UX and delivery, or quick prototypes. And it is not for anyone who needs it working today.
