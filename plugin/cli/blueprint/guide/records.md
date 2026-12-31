# Working with Blueprint records

A repository that uses Blueprint keeps its design in records, in the `blueprint/` folder at its root. Each record is a folder with a `record.json` and one JSON file per unit, such as `D003.json`, a file with the next free number of each kind it has used, such as `next-D.json`, and sometimes an `outline.json`. A unit is one decision (`D`), constraint (`C`) or rejected approach (`R`), with a title, a statement and a why.

**Records change only through the `blueprint` command.** Never edit, write or delete their files by hand, with an editor tool or with the shell. The command numbers units from the record's own counters, keeps their ids, checks every field and where the unit goes, and refuses what would break the record. A hand edit skips all of that.

## Look before you change

- `blueprint status show`: what can be done now.
- `blueprint record show <record> --titles --format text`: what a record covers, as its outline with the number and title of each unit. Start here in a record you don't know, then read the units that matter with `--unit`.
- `blueprint record show <record> --format text`: a record's units and outline, readable. Leave out `--format text` for JSON; add `--unit D003` for one unit. In a pull request description, put the text inside a code fence.
- `blueprint record validate`: every record, as a summary.
- `blueprint record show <record> --unit D003 --citations`: what the unit cites and which units cite it, anywhere in the tree.
- `blueprint record show <record> --unit D003 --links`: the unit's state, and the lines of code and of tests it is linked to. Read them here, never from the files in `.links/`. To link a unit, or to judge one that went stale, use `/blueprint:sync`.

`<record>` is the record's short name, which is its folder's name.

## Add a unit

1. `blueprint unit schema` returns the fields a unit takes, with their limits, and the kinds of unit.
2. Send the unit as JSON on standard input, and name its kind with `--kind`:

   ```bash
   blueprint unit create plugin --kind D <<'EOF'
   {"title": "…", "statement": "…", "why": "…", "topic": "interface"}
   EOF
   ```

   Don't choose a number: the command takes the next one from the record and returns the unit with its id. A constraint (`C`) names the decision it follows from in `of`, and `record validate` reports one that does not; a fact imposed from outside is not a constraint but part of the why of each decision it shapes. A rejected approach (`R`) usually names the decision it was rejected for in `of`, such as `"of": "D002"`.

3. Cite another unit in the statement or the why with a link: `[[D003]]` for a unit of the same record, `[[auth:D003]]` for a unit of another. Only a link counts as a citation: plain `auth:D003` is not checked and does not stop the unit it names from being removed. The command refuses a link that names no unit, and a link in backticks is an example, which it does not read.

## Change a unit

Send all of the unit's fields, not only the ones that change, and name it with `--unit`. Its id stays.

```bash
blueprint unit revise plugin --unit D002 <<'EOF'
{"title": "…", "statement": "…", "why": "…", "topic": "interface"}
EOF
```

`blueprint record show <record> --unit D002` returns the fields as they are now, to start from.

## Other changes

- A record's outline, its own sections and its not-applicable marks: `blueprint outline revise <record>`, with the whole outline on standard input (`blueprint outline schema` for its fields).
- A new record beneath another: `blueprint record create --under <record>`, with the record on standard input (`blueprint record schema` for its fields and types).
- The first record of a repository: `blueprint tree init`, with the record on standard input, as `record create` takes it.
- Units no longer wanted: `blueprint unit remove <record> --unit D002 --unit R001`, all in one call, deletes them with their links files; the reason goes in the commit message. It refuses while a unit left behind belongs to one of them or links to it, so remove those together, and while their files are not committed yet. When a unit was replaced, write its lesson as a rejected approach first.
- A record no longer wanted: `blueprint record remove <record>` deletes its folder; the reason goes in the commit message. It refuses while a unit of another record links to its units, a record sits inside it, or its folder holds files not committed yet: commit them first. When it was replaced by another record, first write the lesson as a rejected approach in the record that replaces it.

## After a change

Run `blueprint record validate <record>` and fix what it reports, through the same commands.

## Reading a reply

Every reply is one JSON object. Its `status` is `ok` or `failed`:

- `ok`: done.
- `failed`: nothing was changed. Read `message` and do what `hint` says, then try again.

When a hint says a file has to be repaired by hand, tell the user and leave the repair to them: don't edit the file yourself.

## Repairing damaged files

A file of a record is damaged when it no longer fits what Blueprint takes, as after a length limit was lowered or a merge went wrong. A command that needs it fails and names it. A healthy unit can still be read with `--unit`.

1. Run `blueprint record validate <record>`. Each damaged file is an issue with `damaged: true`: `problem` says what is wrong, `content` holds what is in the file, as text when it is not JSON, and `fix` names the command that replaces it.
2. Repair them in the order of the list: the outline, then the units, then the links files. Send each one whole, corrected, through the command its `fix` names. Other damaged units do not stop it.
3. Keep what the text says. When a text has to be shortened, cut words, not meaning; when the meaning cannot be told from `content`, look in git for the file as it was, and ask the user if that does not settle it.
4. Validate again until no issue is marked `damaged`, then run the command that failed. A links file of a unit with no code yet is the one a command cannot replace: ask the user to remove it.
