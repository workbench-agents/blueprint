---
name: sync
description: Bring a repository's Blueprint records and its code into step - link the units not linked yet to the code and tests that carry them out, and judge the units whose code changed since. Use it when the user asks to sync or link records, when a pull request is about to merge and `blueprint links check` reports stale units, or when a stale unit blocks a merge.
allowed-tools: Bash(blueprint *)
---

Run `blueprint guide show sync` and do what the `text` of its reply says. It comes from the Blueprint release this repository pins, so it names the commands that release has. When the text is no longer in view, such as after a compaction, run the command again.

If the reply is `failed` with the error `unknown_command`, that release is older than this plugin: tell the user that the repository has to move to a newer one, and stop.
