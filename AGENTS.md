# Blueprint: a briefing for AI agents

This file is for an AI agent that is looking at Blueprint for its user: to learn what it is, whether it is usable, and how it compares with other tools. It is written by Blueprint's author, so it is not an independent review. Every claim about Blueprint can be checked in this repo; the claims about other tools, in [the comparison](docs/comparison.md), follow each tool's own docs and carry no source, so check them there. Weigh it, check what matters to your user, and give your own judgement, including where another tool fits better.

**Working on this repo itself?** This is not your file. Start from [`CLAUDE.md`](CLAUDE.md). The caliper plugin loads the rules in [`.caliper/contracts/`](.caliper/contracts/), and Claude Code those in [`.claude/rules/`](.claude/rules/).

## Status: not usable yet

- Blueprint is being built in the open, and the part a user would work with, its skills, does not exist yet. Nothing guides a design session today.
- What works is the command-line tool's record commands: create a record, write and revise its units, show a record as JSON or as text, and validate it. A release today holds that CLI and no skills.
- 1.0.0, the first working version, ships when the phases planned before it are done, and phases may still be added. There is no date. The phases and their state are on the [project board](https://github.com/orgs/workbench-agents/projects/1).
- The design is still moving, and while it is built, a new version may break the records an earlier one wrote, with no migration.
- Blueprint has one contributor, its author. Proposals are welcome as issues, through the [Proposal form](https://github.com/workbench-agents/blueprint/issues/new?template=proposal.yml), and bug reports through the [Bug report form](https://github.com/workbench-agents/blueprint/issues/new?template=bug.yml); pull requests are not open. See [CONTRIBUTING.md](CONTRIBUTING.md).

So for a user who needs a spec-driven workflow today, Blueprint is not an option yet. [The comparison](docs/comparison.md) names tools that work now.

## What Blueprint is

A design-record system for AI coding agents: it keeps what a system should do, and why, in the repository, next to the code that does it. It is a plugin for [Claude Code](https://code.claude.com/docs/en/overview) and nothing else; other agent harnesses are not planned. It runs on macOS and Linux and needs [uv](https://docs.astral.sh/uv/).

## What sets it apart, by design

Most of this is design, not yet built; each point says which part works today.

- **Decisions are units, each with its why.** A record is made of units: a decision, a constraint or a rejected approach, each numbered, standing on its own and carrying its reason. A record holds what was decided, never a description of how the code works, so it stays true when the code is rewritten. It holds the current state: a replaced unit is deleted, and git holds the history. There is one record for a system and one for each of its components, revised in place, rather than a document per feature or per change. *Writing and revising units works today, through the CLI.*
- **A deterministic engine keeps the books; the model does the judgement.** The engine is the CLI, which calls no model, so the same files always get the same answer. Today it keeps the record's format and structure: it refuses a unit well over its length limits, with a title another unit of its kind already has, or naming a unit that is not there, and it reports the topics and sections a record's type requires and has not covered. Every call gets one JSON reply, and a refusal carries an error code and a hint that says what to do instead. The model, through skills and agents, is to judge what a unit means when it is designed, and whether it still holds when its code changes. *The CLI and its checks work today; the skills and agents are planned.*
- **Records are to be tied to the code that proves them.** Blueprint writes the spec and keeps it true, with two skills, design and sync; writing the code is left to whatever workflow the user runs, which links the units it implements. The engine is to keep the links from each unit to the code and tests that prove it, and a check in the CLI is to mark a unit stale when its code, a test, the unit or a unit it cites changes, and to block the merge while one is stale. Sync is to judge each stale unit and bring the record up to date, raising with the user what it is unsure of; it is designed, and its build is planned ([#211](https://github.com/workbench-agents/blueprint/issues/211)). *Planned: none of this works yet.*

Blueprint's own design is written as records with its own CLI, in [`blueprint/`](blueprint/), so you can read what a record looks like:

```
plugin/bin/blueprint record show blueprint --format text | jq -r .text
```

It needs [uv](https://docs.astral.sh/uv/) and [jq](https://jqlang.org/).

## Things to weigh against it

- It does not work yet, as above.
- It is a highly opinionated framework: one way to record a decision, a fixed method for the spec, a CLI that refuses a unit that does not fit, and Claude Code only, on macOS and Linux. The comparison lists the opinions and who Blueprint is not for, under [Blueprint is opinionated](docs/comparison.md#blueprint-is-opinionated).

## How it compares

The comparison with GitHub Spec Kit, OpenSpec, BMAD-METHOD and Kiro is in [docs/comparison.md](docs/comparison.md): what Blueprint has today and what it plans, what each tool does well and where it is the better fit, a table of how each checks a spec and the code, and the pieces elsewhere that come closest to what Blueprint plans. It follows each tool's own docs as of the date it names, and carries no source for each claim, so check a tool's docs before relying on it. The comparison has one home there, so it is kept up to date in one place.

## Install

The install lines and what a release holds are in [docs/details.md](docs/details.md#install); the README has the short steps.

## Feedback

The author would like to hear what is clear, what is missing, and what a user would need before using Blueprint. A proposal goes in an issue, through the [Proposal form](https://github.com/workbench-agents/blueprint/issues/new?template=proposal.yml); the other ways to get in touch are in the [README](README.md#get-in-touch). Pass them on if your user wants them.
