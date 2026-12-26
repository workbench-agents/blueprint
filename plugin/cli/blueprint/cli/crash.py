import os
import platform
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

from blueprint.cli.reply import RefusalError
from blueprint.status.commands import version


def crash_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state) / "blueprint" / "crashes"


def release() -> str:
    try:
        return version()
    except (RefusalError, OSError, ValueError):
        return "unknown"


def command_line(argv: list[str]) -> str:
    # The command's two words and its flags are Blueprint's own names; every other argument is the user's.
    return " ".join(["blueprint", *argv[:2], *(arg if arg.startswith("--") else "<value>" for arg in argv[2:])])


def short_path(filename: str) -> str:
    # As it is imported, such as blueprint/cli/main.py: the full path names the user's folders.
    folders = [folder for folder in sys.path if folder and Path(filename).is_relative_to(folder)]
    return str(Path(filename).relative_to(max(folders, key=len))) if folders else Path(filename).name


def trace(exc: BaseException) -> str:
    # A traceback without the exceptions' messages, which may quote the user's text, as pydantic's do.
    frames = [
        traceback.FrameSummary(short_path(frame.filename), frame.lineno, frame.name, line=frame.line)
        for frame in traceback.extract_tb(exc.__traceback__)
    ]
    own = "".join([*traceback.format_list(frames), f"{type(exc).__qualname__}\n"])
    earlier = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return f"{trace(earlier)}\nthen:\n\n{own}" if earlier else own


def save(exc: Exception, argv: list[str]) -> Path | None:
    now = datetime.now(UTC)
    # The report is made to go in a public issue, so it holds nothing of the user's project.
    report = "\n".join(
        [
            f"time: {now.isoformat(timespec='seconds')}",
            f"blueprint: {release()}",
            f"command: {command_line(argv)}",
            f"python: {platform.python_version()} on {platform.platform()}",
            "",
            trace(exc),
        ]
    )
    try:
        path = crash_dir() / f"{now:%Y%m%dT%H%M%S}-{os.getpid()}.txt"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.write(report)
    except (OSError, RuntimeError):  # RuntimeError: no home folder can be worked out
        return None
    return path
