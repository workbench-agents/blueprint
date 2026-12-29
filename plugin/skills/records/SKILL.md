---
name: records
description: How to read and change Blueprint's design records — the JSON files in a repository's `blueprint/` folder — through the `blueprint` command. Use it before you add, change or check a decision, constraint or rejected approach in a record, or create a record.
allowed-tools: Bash(blueprint *)
---

Run `blueprint guide show records` and do what the `text` of its reply says. It comes from the Blueprint release this repository pins, so it names the commands that release has. When the text is no longer in view, such as after a compaction, run the command again.

If the reply is `failed` with the error `unknown_command`, that release is older than this plugin: tell the user that the repository has to move to a newer one, and stop.
