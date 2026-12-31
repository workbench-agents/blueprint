import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from blueprint.shared.reply import ErrorCode, RefusalError

# One file for the workbench's tools, a section each: Blueprint reads and writes [blueprint] and ignores the rest.
PIN_FILE = ".workbench.toml"
SECTION = "blueprint"
# The table beneath it that says what coverage counts; the coverage commands alone read what it holds.
COVERAGE = "coverage"
# The one that says how its tests run; `verify try` alone reads what it holds.
VERIFY = "verify"
VERSION = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=VERSION)
    coverage: object = None
    verify: object = None


# The section in the one form the launcher's shell (plugin/lib/pin.sh) reads: the header on a line of its own, then the
# version line. What is read here is only trusted when tomllib reads the same.
WRITTEN = re.compile(
    r"^[ \t]*\[blueprint\](?:[ \t][^\n]*)?\r?\n"
    r"(?:(?![ \t]*\[|version = \"[0-9]+\.[0-9]+\.[0-9]+\")[^\n]*\n)*"
    r"version = \"([0-9]+\.[0-9]+\.[0-9]+)\"",
    re.MULTILINE,
)


def with_pin(text: str, version: str) -> str:
    """The text of a file with no [blueprint] section, with one added at its end and nothing else changed."""
    section = (
        "# The Blueprint release this repository uses: the blueprint command runs it, whatever release of the\n"
        "# plugin is installed. blueprint repo setup wrote it; a move to another release changes this line.\n"
        f"[{SECTION}]\n"
        f'version = "{version}"\n'
    )
    gap = "" if not text else "\n" if text.endswith("\n") else "\n\n"
    end = "\r\n" if "\r\n" in text else "\n"
    return text + (gap + section).replace("\n", end)


def text_of(path: Path) -> str:
    """The file's text with its line endings as they are, or nothing when there is no file."""
    if not path.exists():
        return ""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{path} is not UTF-8 text.",
            "Tell the user: that file has to be corrected by hand before Blueprint can use it.",
        ) from None


def section(path: Path) -> dict[str, object] | None:
    """What [blueprint] holds, or None when the file has no such section."""
    try:
        return tomllib.loads(text_of(path)).get(SECTION)
    except tomllib.TOMLDecodeError as error:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{path} is not valid TOML: {error}.",
            "Tell the user: that file, which the workbench's tools share, has to be corrected by hand.",
        ) from None


def read(path: Path) -> str | None:
    """The pinned version, or None when the file has no [blueprint] section, nor lines the launcher takes for one."""
    found = section(path)
    written = WRITTEN.search(text_of(path))
    if found is None and written is None:
        return None
    try:
        version = Release.model_validate(found).version
    except ValidationError:
        version = None
    if version is None or written is None or written[1] != version:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"[{SECTION}] in {path} cannot be read as a Blueprint pin.",
            f"Tell the user: the header [{SECTION}] must be on a line of its own, with one key below it, on a line "
            'that starts version = "x.y.z", just so, and nothing else but the tables '
            f"[{SECTION}.{COVERAGE}] and [{SECTION}.{VERIFY}].",
        )
    return version
