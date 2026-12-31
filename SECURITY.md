# Security policy

## Report a vulnerability

Please report a vulnerability privately, never in an issue, a Proposal, a Bug report or a pull request: on the repo's Security tab, choose **Report a vulnerability**, or go straight to [the form](https://github.com/workbench-agents/blueprint/security/advisories/new). Only I can read what you send there. Say what you found, how to reproduce it, and which version or commit you ran.

If the button is missing or the form refuses you, email [dimalurie@gmail.com](mailto:dimalurie@gmail.com), without details in the subject.

## What is covered

- The plugin, the folder [`plugin/`](https://github.com/workbench-agents/blueprint/tree/main/plugin), which is what a user installs: the `blueprint` launcher and its command-line tool, the hooks and the skills.
- What builds and publishes it: the workflows in [`.github/`](https://github.com/workbench-agents/blueprint/tree/main/.github), the release step of [caliper](https://github.com/workbench-agents/caliper), at the version [`.workbench.toml`](https://github.com/workbench-agents/blueprint/blob/main/.workbench.toml) pins, and its entry in the marketplace, [workbench-agents/workbench](https://github.com/workbench-agents/workbench). A flaw there can reach what users install.

A flaw in the latest release, or on `main` before it is released, is looked at, and a fix ships in a new release; an older release is not patched.

Blueprint is a work in progress, not ready for real work (see the [README](https://github.com/workbench-agents/blueprint#readme)), so no one should depend on it today.

## What to expect

Blueprint is a one-person project. I read every report, but I cannot promise a time to answer it or to fix what it finds.
