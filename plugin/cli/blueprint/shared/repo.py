import fcntl
import json
import os
import shutil
import subprocess
from collections.abc import Collection, Generator
from contextlib import contextmanager
from pathlib import Path

from blueprint.cli.reply import ErrorCode, RefusalError
from blueprint.tree.store import RECORDS_FOLDER


def repo_root() -> Path:
    try:
        here = Path.cwd()
    except FileNotFoundError:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            "The current folder no longer exists.",
            "Run the command from inside the repository whose records are meant.",
        ) from None
    for folder in (here, *here.parents):
        if (folder / ".git").exists():
            return folder
    raise RefusalError(
        ErrorCode.ENVIRONMENT,
        "The current folder is not inside a git repository.",
        "Run the command from inside the repository whose records are meant.",
    )


@contextmanager
def file_errors_refused() -> Generator[None]:
    # A file or folder in a state Blueprint cannot work with is the user's to fix, not a bug to report.
    try:
        yield
    except OSError as error:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{error.strerror}: {error.filename}",
            "Tell the user: that file or folder has to be fixed by hand before Blueprint can use it.",
        ) from None


@contextmanager
def locked(folder: Path) -> Generator[None]:
    handle = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def json_text(data: object) -> str:
    return json.dumps(data, indent=2) + "\n"


def write_json(path: Path, data: object) -> None:
    write_text(path, json_text(data))


def write_text(path: Path, text: str, *, keep_mode: bool = False) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(text.encode())
        if keep_mode and path.exists():
            shutil.copymode(path, temporary)
        # A process killed here leaves the old file or the new one, never half of one.
        temporary.replace(path)
    except OSError as error:
        # The temporary file is gone by the time the reply is read: name the file that was being written.
        raise OSError(error.errno, error.strerror, str(path)) from None
    finally:
        temporary.unlink(missing_ok=True)


def git(root: Path, *args: str, failed: str = "", allowed: Collection[int] = (0,)) -> bytes:
    # What git answers, or a refusal that opens with failed: what git could not do, when its command's name says little.
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, env=os.environ | {"LC_ALL": "C"}, check=False
    )
    if result.returncode not in allowed:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{failed or f'git {args[0]} failed'}: {result.stderr.decode(errors='replace').strip()}",
            "Run the command in a git repository, where git works.",
        )
    return result.stdout


def uncommitted(root: Path, paths: list[Path]) -> list[str]:
    # What git does not hold in the files and folders: changed, staged or untracked files, by path from the root. A file
    # only deleted is not one of them, as git holds what it was.
    named = [str(path) for path in paths]
    failed = f"git could not tell what is committed in {', '.join(named)}"
    answer = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--", *named, failed=failed)
    # Each entry is two status letters, a space and the path; a rename carries its old path as the next entry.
    entries = answer.decode(errors="replace").split("\0")
    found: list[str] = []
    skip = False
    for entry in entries:
        if skip or not entry:
            skip = False
            continue
        if set(entry[:2]) - {"D", " "}:
            found.append(entry[3:])
        skip = entry[0] in "RC"
    return found


def discard(root: Path, paths: list[Path]) -> None:
    # All or nothing: each path is moved into one hidden folder first, and moved back if any move fails; only
    # then is that folder deleted. The tree walk skips a dot-folder, so a leftover is never read as a record.
    holding = root / RECORDS_FOLDER / f".removing-{os.getpid()}"
    holding.mkdir()
    moved: list[tuple[Path, Path]] = []
    try:
        for index, path in enumerate(paths):
            target = holding / f"{index}-{path.name}"
            path.rename(target)
            moved.append((path, target))
    except OSError:
        for path, target in reversed(moved):
            target.rename(path)
        holding.rmdir()
        raise
    shutil.rmtree(holding, ignore_errors=True)
