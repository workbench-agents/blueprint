import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from blueprint.shared import repo

OUTPUT_LIMIT = 1500
# A break can make a loop print for ever.
LOG_LIMIT = 20_000_000
STOPS = (signal.SIGTERM, signal.SIGHUP)
# What a run in the copy keeps of the user's environment: where programs are, how text is written, and how the network
# is reached. The rest is left out, as it can hold a secret or point to the user's own files (verify-try:D003).
KEPT = re.compile(
    r"PATH|LANG|LC_[A-Z]+|TZ|(HTTPS?|NO|ALL)_PROXY|SSL_CERT_(FILE|DIR)|(REQUESTS|CURL)_CA_BUNDLE|NODE_EXTRA_CA_CERTS",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Ran:
    passed: bool
    output: str


@dataclass(frozen=True)
class Scratch:
    # One folder that is deleted at the end. In it `at` holds all that a run can find by itself: the copy of the
    # repository, a home and a temporary folder. `kept` is what `at` was before any run.
    folder: Path
    env: dict[str, str]

    @property
    def at(self) -> Path:
        return self.folder / "at"

    @property
    def root(self) -> Path:
        return self.at / "repo"

    def keep(self) -> None:
        self.at.rename(self.folder / "kept")

    def fresh(self) -> None:
        # Every run starts from the same state, whatever the one before it wrote or deleted. The path stays the same,
        # as what the setup installed can name it.
        delete(self.at)
        shutil.copytree(self.folder / "kept", self.at, symlinks=True, ignore=no_files)

    def write(self, files: dict[str, bytes]) -> None:
        # A tool that keeps what it built knows a change by a file's time and size, and the setup may have built from
        # this file within the same second.
        later = time.time() + 2
        for file, data in files.items():
            (self.root / file).write_bytes(data)
            os.utime(self.root / file, (later, later))

    def run(self, command: str, seconds: float) -> Ran:
        # The output goes to a file: a process the tests leave behind would keep a pipe open.
        log = self.folder / "output"
        with log.open("wb") as out:
            process = subprocess.Popen(
                ["/bin/sh", "-c", command],
                cwd=self.root,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                stopped = wait(process, log, seconds)
            finally:
                end_group(process)
        return Ran(process.returncode == 0 and not stopped, tail(log) + stopped)


def no_files(folder: str, names: list[str]) -> list[str]:
    # A socket or a pipe that the setup left cannot be copied.
    return [name for name in names if (path := Path(folder, name)).is_socket() or path.is_fifo()]


def wait(process: subprocess.Popen[bytes], log: Path, seconds: float) -> str:
    # Why the run was stopped, or nothing when it ended by itself.
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with suppress(subprocess.TimeoutExpired):
            process.wait(0.5)
            return ""
        if log.stat().st_size > LOG_LIMIT:
            return "\nStopped, as it printed without end."
    return f"\nStopped after {seconds:.0f} seconds."


def end_group(process: subprocess.Popen[bytes]) -> None:
    # What the tests started ends with them.
    with suppress(ProcessLookupError, PermissionError):  # macOS answers the second for a group that has ended
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def tail(log: Path) -> str:
    with log.open("rb") as file:
        # A character takes at most four bytes.
        file.seek(max(0, log.stat().st_size - 4 * OUTPUT_LIMIT - 4))
        cut = file.tell() > 0
        text = file.read().decode(errors="replace").strip()
    return f"[...]{text[-OUTPUT_LIMIT:]}" if cut or len(text) > OUTPUT_LIMIT else text


@contextmanager
def scratch(root: Path) -> Generator[Scratch]:
    # A stop from outside, as when the agent's call runs out of time, still deletes the copy.
    before = {stop: signal.signal(stop, lambda *_: sys.exit(1)) for stop in STOPS}
    folder = Path(tempfile.mkdtemp(prefix="blueprint-")).resolve()
    try:
        made = Scratch(folder, environment(root, folder))
        for name in ("home", "tmp"):
            (made.at / name).mkdir(parents=True)
        copy(root, made)
        yield made
    finally:
        for stop in STOPS:
            signal.signal(stop, signal.SIG_IGN)
        delete(folder)
        for stop, handler in before.items():
            signal.signal(stop, handler)


def environment(root: Path, folder: Path) -> dict[str, str]:
    kept = {name: value for name, value in os.environ.items() if KEPT.fullmatch(name)}
    # A program installed in the repository, or in another working tree of it, runs the code there, not the copy's.
    listed = repo.git(root, "worktree", "list", "--porcelain").decode(errors="surrogateescape").splitlines()
    trees = [Path(line.removeprefix("worktree ")).resolve() for line in listed if line.startswith("worktree ")]
    paths = [
        path
        for path in kept.get("PATH", os.defpath).split(os.pathsep)
        if path and not any(Path(path).resolve().is_relative_to(tree) for tree in trees)
    ]
    return kept | {
        "PATH": os.pathsep.join(paths),
        "HOME": str(folder / "at" / "home"),
        "TMPDIR": str(folder / "at" / "tmp"),
        # Without its .git the copy would be taken for a part of a repository around the temporary folder.
        "GIT_CEILING_DIRECTORIES": str(folder / "at"),
    }


def copy(root: Path, made: Scratch) -> None:
    # A clone holds what git does and nothing it ignores, so no installed package that points back to the repository.
    # It keeps no remote to push to.
    failed = "git could not copy the repository"
    # The user's settings can be what lets git read the repository. GIT_DIR and the like, which a git hook sets, would
    # send these calls to the repository itself.
    env = {name: value for name, value in os.environ.items() if not re.match(r"GIT_(?!CONFIG)", name)}
    options = ("-q", "--template=", "--origin=origin")
    repo.git(
        root, "-c", "core.hooksPath=/dev/null", "clone", *options, str(root), str(made.root), failed=failed, env=env
    )
    repo.git(made.root, "remote", "remove", "origin", failed=failed, env=env)
    # A folder comes before what is in it, so one that was a file or a symlink is gone before its files come.
    changed = sorted({path for _, paths in repo.changed(root) for path in paths})
    for path in changed:
        remove(made.root / path)
    for path in changed:
        # Beneath a symlink there is nothing of the repository's own: git names there what HEAD had.
        if not any((root / above).is_symlink() for above in Path(path).parents):
            bring(root / path, made.root / path)
    drop_links_out(made.root)


def drop_links_out(copied: Path) -> None:
    # Through a symlink that leads out of the copy a break could reach the user's files.
    for folder, folders, files in os.walk(copied):
        for name in [*folders, *files]:
            path = Path(folder, name)
            if path.is_symlink() and not stays_in(path, copied):
                path.unlink()


def stays_in(link: Path, folder: Path) -> bool:
    try:
        return not link.readlink().is_absolute() and link.resolve().is_relative_to(folder)
    except RuntimeError:  # it leads back to itself
        return False


def remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def bring(source: Path, target: Path) -> None:
    # git names no folder but a submodule or another repository, which stays empty, as in a clone.
    if source.is_dir() and not source.is_symlink():
        target.mkdir(parents=True, exist_ok=True)
    elif source.is_symlink() or source.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)


def delete(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        # Some tools write folders that cannot be written to, which stops a delete.
        subprocess.run(["chmod", "-R", "u+rwx", str(folder)], capture_output=True, check=False)
        shutil.rmtree(folder, ignore_errors=True)
