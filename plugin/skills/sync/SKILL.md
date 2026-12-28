---
name: sync
description: Bring a repository's Blueprint records and its code into step - link the units not linked yet to the code and tests that carry them out, and judge the units whose code changed since. Use it when the user asks to sync or link records, when a pull request is about to merge and `blueprint links check` reports stale units, or when a stale unit blocks a merge.
allowed-tools: Bash(blueprint *)
---

# Sync the records with the code

A unit is one decision (`D`) or constraint (`C`) of a record. Its link says where its code is (anchors) and which tests prove it (proofs). A link states that the code does what the unit says today, all of it, so link a unit only when that is true.

Sync writes through the `blueprint` command alone. It changes no code and no test, and a unit's wording only when the user said to go on without them.

## 1. Pick the units, and read

`blueprint links check` lists the `stale` units, each with its reasons and its baseline, and the `planned` ones, which have no link. Take the ones the user named; else the stale ones. Past about eight, work in batches, a record at a time.

For each unit, read its text and its whole link: `blueprint record show <record> --unit D003 --unit D004 --links`. Read any contract, `CLAUDE.md` or doc that says the same thing: it is the quickest way to tell what was meant.

- **A planned unit:** go to the code. When you doubt what was meant, read the commits that wrote the unit, from `git log -- <the unit's file>`.
- **A stale unit:** read the whole change since its baseline, not only the lines under its anchors, as what breaks a unit is often beside them. Start with the files its link names, then `git log --stat <baseline>..` for the rest. In a large change, save `git diff -M -C --color=always --color-moved=zebra --color-moved-ws=ignore-all-space <baseline>` to a file: it colours lines that only moved apart from lines that are new. Read every new line that bears on the unit. A place with `now: null` was edited, or moved to another file, or never was where the link says: search for its name.

## 2. Check each unit, claim by claim

Do this for a stale unit as for a planned one. Never just move the old ranges: the old link may have missed a claim, or pointed at another unit's code.

1. Split the title and the statement into claims: each thing that can be true or false by itself. "Only", "never", "every", "without" and a list that reads as complete are claims too. The why is not a claim.
2. For each claim, find the code that carries it out, and read it. Follow what happens, not a keyword, from the command the user runs to the end. For a "never" or an "only", look for the code that would break it, in callers and in what is called.
3. For each claim, find the test that would fail if it stopped being true, and name the break it would catch. A test that only looks for a word in a file, or replaces the very code with a stand-in, proves nothing. A claim with no such test has no proof: report that, and go on.
4. Mark the claim:
   - `holds`.
   - `differs`: someone who relied on the unit would do the wrong thing, or be wrong about what the code does. A wrong number or name, a denied case that happens, and a missing case in a list that reads as complete are differences. A detail or an exception the unit leaves out is not, while what it says stays true: a unit is shorter than its code, and another unit may hold the rest.
   - `not built`: no code for it yet.
   - `not code`: a rule for people, a setting kept outside the repository, or something another system does.

A claim that something is absent, such as "no git hook", holds when you looked and found none, and needs no anchor.

**When the code is text**, such as a skill, a prompt or a rule that ships: what an agent does holds only when some text tells it so. The anchor is the whole line or lines that say the claim, or the headings for a claim about the order of a text; one line may carry several units. Tests rarely prove such text, so do not hunt for proofs.

## 3. Give the unit one verdict

| Verdict | When | Link it? |
|---|---|---|
| `conflict` | a claim differs, and nothing shows it was meant | no |
| `revise` | a claim differs, and it was meant | no |
| `not built` | a claim has no code yet | no |
| `in step` | every claim holds, apart from any that are `not code` | yes |
| `not code` | no claim is carried out by code | no |

When two fit, take the one higher in the table.

A difference was meant when something besides the code says so: the commit message, or a rule, a doc, another unit or a test changed to expect it. Silence does not say so, and neither does a comment in the code. When they disagree, say so.

Say how sure you are: `high` when you read the code and the assertion for every claim, `medium` when a claim rests on inference, `low` when you could not tell.

**Link a stale unit that is in step only when you are sure and little depends on it.** Unless they said to go on without them, ask the user first when you are less than `high`, or when its impact is high: the unit is a constraint, other units cite it or belong to it, an anchor or a proof was lost, or a proof changed. Lines that moved to another file unchanged are neither lost nor changed, though the check cannot tell. A planned unit in step is linked without asking.

A stale unit you do not link stays stale. That is right: it keeps the difference in sight, and holds the merge, until it is settled.

## 4. Link the units that are in step

- An anchor is the smallest run of whole statements that would have to change for the claim to change. A proof is a whole test function, with its decorators.
- Link the source, not a copy made from it: the template, not the file it is written to. When the source is in another repository, link the copy here.
- Put the claim in each place's `name`, in a few words. Nothing else keeps which lines carry which claim.
- Lines that stand twice in a file are refused: widen the range until it is the only one.
- Write the JSON to a temporary file, one for each unit, and run `blueprint unit link <record> --unit D003 < /full/path/D003.json`, one call at a time. `blueprint unit schema` gives the shape, as `link_schema`. The call replaces the unit's whole link.
- An empty `gaps` in the reply says that the unit has some proof, not that each claim has one.
- When all are linked, run `blueprint links check` again: only what you left unlinked may still be stale or planned.

## 5. Look for decisions no unit holds

Did what you read settle something that no unit records, such as a new rule in the change, or break a unit you were not asked about? Name it with its lines, once. Do not write a unit: only the user knows why it was decided.

## 6. Report

1. **What the user has to decide**, one item each, most serious first.
   - A `conflict`: what the unit says, what the code does and where, and both ways out, with the new wording for the one that keeps the code.
   - A `revise`: the full new statement, and a new why when the change made it untrue, each at most 300 characters by `wc -m`. It says what was decided, never how the code does it. When a rule or a doc still says the old thing, name it.
   - A unit in step that waits for the user's word, why, and the file with the link ready to write.
   - The decisions no unit holds.
2. **One line for each unit:** verdict, how sure you are, its impact when it was stale, a line of reasons, and what you linked. Say so when the old link was wrong. In a pull request, put this table in its description.
3. **The claims with no proof**, and whether you ran the proofs. Run them only in an environment that is already set up. Never break code to test a proof, unless in a copy with a throwaway home folder.

## When the user said to go on without them

Link every unit that is in step. Settle a `revise` yourself: `blueprint unit revise <record> --unit D003 < file`, with every field and the wording changed as little as makes it true, then link it. List each old and new statement in the report.

A `conflict` and a `not built` still wait for the user: new wording there would hide a mistake, or drop a decision.
