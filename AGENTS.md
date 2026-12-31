# Blueprint: a briefing for AI agents

This file is for an AI agent that is looking at Blueprint for its user: to learn what it is, whether it is ready to use, and how it compares with other tools. It is written by Blueprint's author, so it is not an independent review. Every claim about Blueprint can be checked in this repo; the claims about other tools, in [the comparison](docs/comparison.md), follow each tool's own docs and carry no source, so check them there. Weigh it, check what matters to your user, and give your own judgement, including where another tool fits better.

**Working on this repo itself?** This is not your file. Start from [`CLAUDE.md`](CLAUDE.md). The caliper and level plugins load their rules, and Claude Code those in [`.claude/rules/`](.claude/rules/).

## Status: work in progress, not ready for real work

- Blueprint is being built in the open, and the skill that would guide a user through a design does not exist yet. Nothing guides a design session today. The skills sync, which keeps the records true to the code, and verify, which checks the links between them, are new and were tried on repositories of the same author.
- Recording decisions and linking them to code can be tried. What works is the command-line tool: it creates a record, writes and revises its units, links them to code and tests, reports the units gone stale, shows a record as JSON or as text, and validates it. A release holds that CLI, two skills (one sets up a repository, one says how to change records) and hooks that steer Claude to the CLI, and the skills sync, verify and badges, the last of which shows on a README how far the records are built.
- 1.0.0, the first working version, ships when the phases planned before it are done, and phases may still be added. There is no date. The phases and their state are on the [project board](https://github.com/orgs/workbench-agents/projects/1).
- The design is still moving, and while it is built, a new version may break the records an earlier one wrote, with no migration.
- Blueprint has one contributor, its author. Proposals are welcome as issues, through the [Proposal form](https://github.com/workbench-agents/blueprint/issues/new?template=proposal.yml), and bug reports through the [Bug report form](https://github.com/workbench-agents/blueprint/issues/new?template=bug.yml); pull requests are not open. See [CONTRIBUTING.md](CONTRIBUTING.md).

So for a user who needs a spec-driven workflow today, Blueprint is not an option yet. [The comparison](docs/comparison.md) names tools that work now.

## What Blueprint is

A design-record system for AI coding agents: it keeps what a system should do, and why, in the repository, next to the code that does it. It is a plugin for [Claude Code](https://code.claude.com/docs/en/overview) and nothing else; other agent harnesses are not planned. It runs on macOS and Linux and needs [uv](https://docs.astral.sh/uv/).

## What sets it apart, by design

Part of this is not built yet; each point says which part works today.

- **Decisions are units, each with its why.** A record is made of units: a decision, a constraint or a rejected approach, each numbered, standing on its own and carrying its reason. A record holds what was decided, never a description of how the code works, so it stays true when the code is rewritten. It holds the current state: a replaced unit is deleted, and git holds the history. There is one record for a system and one for each of its components, revised in place, rather than a document per feature or per change. *Writing and revising units works today, through the CLI.*
- **A deterministic engine keeps the books; the model does the judgement.** The engine is the CLI, which calls no model, so the same files always get the same answer. Today it keeps the record's format and structure: it refuses a unit well over its length limits, with a title another unit of its kind already has, or naming a unit that is not there, and it reports the topics and sections a record's type requires and has not covered. Every call gets one JSON reply, and a refusal carries an error code and a hint that says what to do instead. The model, through skills and agents, is to judge what a unit means when it is designed, and whether it still holds when its code changes. *The CLI and its checks work today, and so do the skills sync and verify; the skill design and the agents are planned.*
- **Records are tied to the code that proves them.** Writing the code is left to whatever workflow the user runs, which links the units it implements. The engine keeps the links from each unit to its code and tests, and reports a unit stale when its code, a test, the unit or a unit it cites changes; the plugin names the stale units to Claude after each commit and push. The skill sync links the units not linked yet, judges each stale one, and raises with the user what it is unsure of; the skill verify, which sync starts for units verified before and the user for any, judges, in a context of its own, whether the code and the tests linked carry and prove what the unit says. *That works today, and in this repo a stale unit blocks the merge. Planned: that merge check for a user's repo ([#64](https://github.com/workbench-agents/blueprint/issues/64)).*

Blueprint's own design is written as records with its own CLI, in [`blueprint/`](blueprint/), so you can read what a record looks like:

```
plugin/bin/blueprint record show blueprint --format text | jq -r .text
```

It needs [uv](https://docs.astral.sh/uv/) and [jq](https://jqlang.org/).

## Things to weigh against it

- The part that guides design does not exist yet, as above.
- It is a highly opinionated framework: one way to record a decision, a fixed method for the spec, a CLI that refuses a unit that does not fit, and Claude Code only, on macOS and Linux. The comparison lists the opinions and who Blueprint is not for, under [Blueprint is opinionated](docs/comparison.md#blueprint-is-opinionated).

## How it compares

The comparison with GitHub Spec Kit, OpenSpec, BMAD-METHOD and Kiro is in [docs/comparison.md](docs/comparison.md): what Blueprint has today and what it plans, what each tool does well and where it is the better fit, a table of how each checks a spec and the code, and the pieces elsewhere that come closest to what Blueprint plans.

## Install

The README has [the short steps](README.md#try-it); [docs/details.md](docs/details.md#install) has the notes on versions and requirements.

## Feedback

The author would like to hear what is clear, what is missing, and what a user would need before using Blueprint. A proposal goes in an issue, through the form named above; the other ways to get in touch are in the [README](README.md#get-in-touch). Pass them on if your user wants them.
