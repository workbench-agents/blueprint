# Blueprint

A unified design-record system, shipped as a Claude Code plugin. Repo: https://github.com/workbench-agents/blueprint

**No backward compatibility while Blueprint is being built.** It has one user, its author. A change may break the records, files and replies an earlier version made: it needs no migration or compatibility path, and such a break is not a breaking change in E7's sense, so its title takes no `!`. Until the user says otherwise.

Agent contracts are numbered rules, each binding the agent in one area: Blueprint's code, a piece of the repo's tooling, or its work with the user. They add to the agent's usual way of working and to any personal configuration it runs with, and win where they disagree. Where a rule departs from a practice the agent might otherwise follow, its **Departs from:** line names it.

Blueprint's own rules (the plugin and its records) are in `.claude/rules/code.md`, which Claude Code loads by itself.

The repo's tooling is [caliper](https://github.com/workbench-agents/caliper), at the version `.caliper.toml` pins, run by the caliper plugin (installed from the workbench marketplace) or with `uvx`; `caliper repo setup` writes its contracts into `.caliper/contracts/`, and most of `.githooks/` and `.github/`; the caliper plugin loads the contracts into every session and subagent, through their index `.caliper/CONTRACTS.md`. Each piece that has rules of its own has a file of them (the hygiene piece has none yet).

The way-of-working rules, how the agent decides with the user, reviews and splits work, come from level (https://github.com/workbench-agents/level): `level repo setup` writes them into `.level/`, pinned in `.level.toml`, and level's plugin loads them into every session and subagent.
