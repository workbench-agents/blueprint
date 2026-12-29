import re
from collections.abc import Collection
from pathlib import Path

from blueprint.links.code import lines_of
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.repo import git

# Renames are found with no practical limit, so that no setting of the user's changes which file a place is looked for
# in (links:D036).
RENAMES = ["-M", "-l32767"]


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
    if not git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)).strip():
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


def left(root: Path, commit: str) -> str:
    # The commit at which the branch left the one named, as a pull request is compared.
    check_full_history(root)
    named = git(
        root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{commit}}", allowed=(0, 1, 128)
    )
    base = git(root, "merge-base", named.decode().strip(), "HEAD", allowed=(0, 1, 128)) if named else b""
    if not base:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"git finds no commit {commit!r} that this branch shares its history with.",
            "Name the branch or the commit the work started from, such as origin/main; fetch it first when it is "
            "missing here.",
        )
    return base.decode().strip()


HUNK = re.compile(rb"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def changed_lines(root: Path, base: str, among: Collection[str]) -> dict[str, set[int]]:
    # The lines of the files named that are new or changed since base in the working tree.
    found: dict[str, set[int]] = {}
    for was, now in changes(root, base).items():
        if now is not None and now in among:
            hunks = git(root, "diff", *RENAMES, "--no-color", "--no-ext-diff", "-U0", base, "--", *{was, now})
            found[now] = {
                line
                for start, count in HUNK.findall(hunks)
                for line in range(int(start), int(start) + int(count or b"1"))
            }
    return found


def lines_at(root: Path, base: str, file: str) -> list[bytes]:
    # What a file held at base; no line when it was not there.
    return lines_of(git(root, "show", f"{base}:{file}", allowed=(0, 128)))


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
