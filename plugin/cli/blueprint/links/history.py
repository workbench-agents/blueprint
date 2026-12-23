import os
import subprocess
from pathlib import Path

from blueprint.cli.reply import ErrorCode, RefusalError

# Renames are found with no practical limit, so that no setting of the user's changes which file a place is looked for
# in (links:D036).
RENAMES = ["-M", "-l32767"]


def git(root: Path, *args: str, allowed: set[int] | None = None) -> bytes:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        env=os.environ | {"LC_ALL": "C"},
        check=False,
    )
    if result.returncode not in (allowed or {0}):
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}",
            "Run the command in a git repository, where git works.",
        )
    return result.stdout


def check_full_history(root: Path) -> None:
    # A shallow clone has lost the commits a baseline may be, and would answer otherwise than a full one.
    if git(root, "rev-parse", "--is-shallow-repository").strip() == b"true":
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            "This clone is shallow, so the commits the links files were last written in may be missing from it.",
            "Fetch the whole history, with `git fetch --unshallow`, or in CI with a checkout of fetch-depth 0, then "
            "run the check again.",
        )


def last_written(root: Path, path: str) -> str | None:
    # The commit that last wrote a file, as git names it for that file alone (links:D008, D038); None when no commit
    # holds it, or there is no commit yet.
    if not git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed={0, 1}).strip():
        return None
    return git(root, "rev-list", "-1", "HEAD", "--", path).decode().strip() or None


def changes(root: Path, base: str) -> dict[str, str | None]:
    # The files changed since base in the working tree, by their path at base: each one's path now, or None when it
    # was deleted.
    fields = git(root, "diff", *RENAMES, "--name-status", "-z", base, "--").decode(errors="surrogateescape").split("\0")
    found: dict[str, str | None] = {}
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index]
        if status[0] == "R":
            found[fields[index + 1]] = fields[index + 2]
            index += 3
        else:
            found[fields[index + 1]] = None if status[0] == "D" else fields[index + 1]
            index += 2
    return found


def dirty(root: Path) -> set[str]:
    # Every file the working tree or the index has otherwise than HEAD: changed, staged, deleted or untracked, a
    # renamed one under both its names.
    found: set[str] = set()
    entries = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").decode(errors="surrogateescape")
    fields = entries.split("\0")
    index = 0
    while index < len(fields) and fields[index]:
        found.add(fields[index][3:])
        if fields[index][0] in "RC":
            index += 1
            found.add(fields[index])
        index += 1
    return found
