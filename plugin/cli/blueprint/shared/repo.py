import fcntl
import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Collection, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path

from blueprint.shared.reply import ErrorCode, RefusalError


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
        if error.filename is None:  # no file to name to the user, so it is answered as a crash
            raise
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


def git(
    root: Path, *args: str, failed: str = "", allowed: Collection[int] = (0,), env: Mapping[str, str] = os.environ
) -> bytes:
    # What git answers, or a refusal that opens with failed: what git could not do, when its command's name says little.
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, env={**env, "LC_ALL": "C"}, check=False)
    if result.returncode not in allowed:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{failed or f'git {args[0]} failed'}: {result.stderr.decode(errors='replace').strip()}",
            "Run the command in a git repository, where git works.",
        )
    return result.stdout


# The hint of a removal refused for what git does not hold.
COMMIT_FIRST = (
    "Commit them first, so that git keeps what the removal deletes, then remove again. git cannot take one it ignores: "
    "tell the user, who moves it elsewhere or stops ignoring it."
)


def changed(root: Path, *args: str, failed: str = "") -> list[tuple[str, list[str]]]:
    # Each file the working tree or the index has otherwise than HEAD: git's two status letters, and its path from the
    # root, with the old one after it when it was renamed. args narrows or widens what git lists.
    answer = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", *args, failed=failed)
    # Each entry is the letters, a space and the path; a rename carries its old path as the next entry. One of
    # `git mv` is told by the first letter, one of `git add -N` by the second.
    entries = iter(answer.decode(errors="surrogateescape").split("\0"))
    return [
        (entry[:2], [entry[3:], next(entries)] if set(entry[:2]) & {"R", "C"} else [entry[3:]])
        for entry in entries
        if entry
    ]


def uncommitted(root: Path, paths: list[Path]) -> list[str]:
    # What git does not hold in the files and folders, by path from the root: changed, staged, untracked and ignored
    # files. Two do not count: a file only deleted, as git holds what it was, and an ignored .DS_Store, which macOS
    # leaves in any folder.
    named = [str(path) for path in paths]
    failed = f"git could not tell what is committed in {', '.join(named)}"
    return [
        path
        for letters, (path, *_) in changed(root, "--ignored", "--", *named, failed=failed)
        if set(letters) - {"D", " "} and not (letters == "!!" and Path(path).name == ".DS_Store")
    ]


def discard(paths: list[Path]) -> None:
    # The caller made sure that git holds the files, so when a delete fails, git brings back the ones already gone.
    try:
        for path in paths:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    except OSError as error:
        named = " ".join(shlex.quote(str(path)) for path in paths)
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"The removal stopped halfway: {error.strerror}: {error.filename}. Some of the files may be gone.",
            f"Bring them back with `git restore {named}`, tell the user what "
            "could not be deleted, and remove again once that is fixed.",
        ) from None
