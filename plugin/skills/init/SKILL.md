---
name: init
description: "Set up a repository to keep its design in Blueprint records, step by step with the user: check what Blueprint needs, pin the repository to a Blueprint release with blueprint repo setup, create the top record of the tree with blueprint tree init, and add the first records beneath it; the plugin, not CLAUDE.md, tells later sessions about them. Use it when the user wants to start using Blueprint in a repository, or asks how to begin."
allowed-tools: Bash(blueprint *)
---

# Setting up a repository for Blueprint

Walk the user through these steps in order, one at a time, saying what each does before you run it. Records change only through the `blueprint` command; never write their files by hand (the skill `/blueprint:records` says how to change them later).

Tell the user first, plainly: Blueprint is a work in progress, not ready for real work. Its skill design does not exist yet, and a later version may change the records' format without a migration. What works today is keeping records through the command, and linking them to the code with the skill sync.

## 1. What Blueprint needs

- uv on the PATH (`uv --version`): the plugin's `blueprint` runs with it, and fetches what it needs on first run.
- git on the PATH (`git --version`): a repository pinned to another release than the plugin's fetches that release with it.
- A git repository: Blueprint keeps its records in `blueprint/` at the repository's root. `git rev-parse --show-toplevel` finds it; if there is none, ask whether to `git init`.
- `blueprint record validate` says how many records the repository has (`checked`). If it has any, it is set up: run step 2 if `.workbench.toml` has no `[blueprint]` section, then stop, as `/blueprint:records` is the skill to use. With none, it answers `"checked": 0`.

## 2. The release it runs on

```bash
blueprint repo setup
```

It adds the section `[blueprint]` to `.workbench.toml` at the repository's root, the file the workbench's tools share, and changes nothing else in it, pinning the repository to the Blueprint release that runs it (`version` in the reply). From then on the `blueprint` command runs that release in this repository, whatever release of the plugin is installed, and each session start says when a newer one is out. Moving to a newer release is a change to that section's version line, in a PR of its own. If it answers `conflict`, the repository already pins another release: leave it as it is.

## 3. The top record

The tree of records has one top record: a `system` record for the whole of what the repository builds. Ask the user for:

- its name, as a person would say it, such as "Acme billing";
- its short name, at most 40 lowercase letters, digits and hyphens, starting with a letter, which names its folder and prefixes links to its units from other records (`[[billing:D003]]`).

```bash
blueprint tree init <<'EOF'
{"name": "Acme billing", "short_name": "billing", "types": ["system"]}
EOF
```

`blueprint record schema` lists every field and type.

## 4. The first records beneath it

Ask what the system is made of: each part that a caller or a reader addresses, such as a service, a library, a command-line tool, a skill or an agent, gets a record beneath the top one. A shallow tree is preferred: a part gets records of its own beneath it only when it has parts that are addressed by themselves. Its types come from what it is (`code`, `command`, `skill`, `agent`, or `system` for a part that has parts of its own). Create them one by one, with the user:

```bash
blueprint record create --under billing <<'EOF'
{"name": "Invoice service", "short_name": "invoices", "types": ["code"]}
EOF
```

`blueprint record schema --type code` says which topics a record of that type must cover; covering them is the work of design, not of setup. A record with no units yet is fine.

## 5. The badges

When the repository is on GitHub, ask whether the user wants its README to show how far the records are built: how many units are planned, implemented, verified and stale, and how much of the code they cover. On a yes, do what `/blueprint:badges` says up to its commit, which is the one of step 7. On a no, add nothing; the skill can be run later.

## 6. The check on GitHub

When the repository is on GitHub, ask the user whether to add a check that fails a pull request when a record is invalid or a unit is stale: its code, its tests, its own text or a unit it cites changed since it was linked. Say what it costs them: a record may be incomplete while none of its units is linked to code. Once one is, that record and the system records above it are invalid until every topic their types require is covered or marked not applicable, so the check is red from the first link until then. On a yes, run `blueprint ci setup`, which writes one workflow that runs the pinned release on every pull request, in a merge queue and on every commit to the default branch; when it is refused, do what the hint says. The check only blocks a merge once the user makes `blueprint-records` a required check in the repository's settings. On a no, add nothing; the command can be run later.

## 7. Check and commit

- `blueprint record validate` checks every record: it should answer `"valid": true`, with `checked` the number of records made. A record with no units yet is valid; covering the topics its types require is the work of design. If a record is invalid, its `invalid` entry says what is wrong; fix it through the command.
- Nothing goes into `CLAUDE.md`: once records exist, the plugin tells each session and each subagent that they change only through the `blueprint` command. A repository that uses Blueprint is assumed to have its plugin.
- Commit `.workbench.toml`, `blueprint/` and what steps 5 and 6 added, the workflows and the README, as the repository usually works; in a repository that uses caliper, through an issue and its branch (`/caliper:caliper`).

## 8. Next

Units, the decisions, constraints and rejected approaches, are added with `blueprint unit create`, as `/blueprint:records` shows. If the repository also uses caliper, `/caliper:init` sets that up.
