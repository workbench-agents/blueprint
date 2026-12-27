import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from blueprint.cli.reply import ErrorCode, RefusalError

# One file for the workbench's tools, a section each: Blueprint reads and writes [blueprint] and ignores the rest.
PIN_FILE = ".workbench.toml"
SECTION = "blueprint"
VERSION = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=VERSION)


# The section as the launcher's shell reads it: the header on a line of its own, then the version line.
# A string or a comment, whichever starts first, so quotes in a comment open no string.
TOKEN = re.compile(r'''"""(?s:.*?)"""|\'{3}(?s:.*?)\'{3}|"(?:\\.|[^"\\\r\n])*"|\'[^\'\r\n]*\'|#[^\r\n]*''')
WRITTEN = re.compile(
    r"""^[ \t]*\[[ \t]*["']?blueprint["']?[ \t]*\][ \t]*(?:#[^\r\n]*)?\r?\n"""
    r"""(?:(?![ \t]*\[)[^\n]*\n)*?[ \t]*version[ \t]*=[ \t]*["']([0-9.]+)["']""",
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


def read(path: Path) -> str | None:
    """The pinned version, or None when the file has no [blueprint] section."""
    try:
        text = text_of(path)
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"{path} is not valid TOML: {error}.",
            "Tell the user: that file, which the workbench's tools share, has to be corrected by hand.",
        ) from None
    if SECTION not in data:
        return None
    # The inside of a multi-line string is no header, whatever it looks like.
    written = WRITTEN.search(TOKEN.sub(lambda m: "" if m[0].startswith(('"""', "'''")) else m[0], text))
    try:
        version = Release.model_validate(data[SECTION]).version
    except ValidationError:
        version = None
    if version is None or written is None or written[1] != version:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"[{SECTION}] in {path} cannot be read as a Blueprint pin.",
            f"Tell the user: the header of the [{SECTION}] table must be on a line of its own, with one key below it, "
            'version = "x.y.z", and nothing else.',
        )
    return version
