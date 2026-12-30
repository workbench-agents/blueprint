---
name: verify
description: Check that the links of a repository's Blueprint units are right - that the linked code carries each claim and that the linked tests would fail if it broke - and record the proven units as verified. It judges in a fresh context, apart from the session that made the links. Use it after units that were verified before were linked again, when the user asks to verify units or links, or to find decisions no test holds.
allowed-tools: Bash(blueprint *) Read Grep Glob Write
context: fork
background: false
---

What to verify: $ARGUMENTS

Run `blueprint guide show verify` and do what the `text` of its reply says. It comes from the Blueprint release this repository pins, so it names the commands that release has. When the text is no longer in view, such as after a compaction, run the command again.

If the reply is `failed` with the error `unknown_command`, that release is older than this plugin: tell the user that the repository has to move to a newer one, and stop.
