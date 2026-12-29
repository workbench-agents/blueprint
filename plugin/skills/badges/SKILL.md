---
name: badges
description: Show on a repository's README how far its Blueprint records are built - a badge with how many units are planned, implemented, verified and stale, and one with how much of the code they cover - kept up to date by a GitHub workflow. Use it when the user wants Blueprint's badges in a repository, asks to update or fix them, or names the code for spec coverage.
allowed-tools: Bash(blueprint *)
---

Run `blueprint guide show badges` and do what the `text` of its reply says. It comes from the Blueprint release this repository pins, so it names the commands that release has. When the text is no longer in view, such as after a compaction, run the command again.

If the reply is `failed` with the error `unknown_command` or `invalid_input`, that release is older than this plugin: tell the user that the repository has to move to a newer one, and stop.
