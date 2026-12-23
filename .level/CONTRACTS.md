<!-- level 0.1.0 wrote this file (level repo setup); to keep your own copy, edit it and delete this line. -->
# level's rules

The way-of-working rules level ships: how an AI coding agent works with its user, whatever tooling the repo uses. `level repo setup` writes them into `.level/contracts/`, and level's plugin loads this index, with the files it names, at the start of every session, again after `/compact`, and at the start of every subagent. The repo's own rules stay wherever it keeps them, never under `.level/`.

They add to the agent's usual way of working and to any personal configuration it runs with, and win where they disagree. Where a rule departs from a common practice, its **Departs from:** line names it. A rule's reason is in level's design records (https://github.com/workbench-agents/level/tree/main/blueprint/level/rules).

@contracts/agreements.md
@contracts/work.md
