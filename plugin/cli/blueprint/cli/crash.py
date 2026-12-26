import os
import platform
import re
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

from blueprint.status.commands import version


def crash_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state) / "blueprint" / "crashes"


def release() -> str:
    try:
        return version()
    except Exception:  # whatever is wrong with the manifest, the crash is still reported
        return "unknown"


def command_line(argv: list[str]) -> str:
    # The command's two words and its flags are Blueprint's own names; every other argument is the user's.
    flag = re.compile(r"--[a-z][a-z-]*")
    return " ".join(["blueprint", *argv[:2], *(arg if flag.fullmatch(arg) else "<value>" for arg in argv[2:])])


def short_path(filename: str) -> str:
    # As it is imported, such as blueprint/cli/main.py: the full path names the user's folders.
    folders = [folder for folder in sys.path if folder and Path(filename).is_relative_to(folder)]
    return str(Path(filename).relative_to(max(folders, key=len))) if folders else Path(filename).name


def raised(exc: BaseException) -> str:
    # A traceback without the exception's message, which may quote the user's text, as pydantic's do.
    frames = [
        traceback.FrameSummary(short_path(frame.filename), frame.lineno, frame.name, line=frame.line)
        for frame in traceback.extract_tb(exc.__traceback__)
    ]
    return "".join([*traceback.format_list(frames), f"{type(exc).__qualname__}\n"])


def trace(exc: BaseException) -> str:
    chain: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    return "\nthen:\n\n".join(raised(each) for each in reversed(chain))


def save(exc: Exception, argv: list[str]) -> Path | None:
    now = datetime.now(UTC)
    try:
        # The report is made to go in a public issue, so it holds nothing of the user's project.
        report = "\n".join(
            [
                f"time: {now:%Y-%m-%dT%H:%M:%SZ}",
                f"blueprint: {release()}",
                f"command: {command_line(argv)}",
                f"python: {platform.python_version()} on {platform.platform()}",
                "",
                trace(exc),
            ]
        )
        path = crash_dir() / f"{now:%Y%m%dT%H%M%S}-{os.getpid()}.txt"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.write(report)
    except Exception:  # a crash here would leave the first one without a reply
        return None
    return path
