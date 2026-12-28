import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from blueprint.shared.reply import ErrorCode, RefusalError

# One file for the workbench's tools, a section each: Blueprint reads and writes [blueprint] and ignores the rest.
PIN_FILE = ".workbench.toml"
SECTION = "blueprint"
VERSION = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=VERSION)


# What a header can be mistaken in: a string, a comment, or an array's brackets.
TOKEN = re.compile(
    r'''"""(?:\\.|[^\\])*?"{3,5}|\'{3}.*?\'{3,5}|"(?:\\.|[^"\\\r\n])*"|\'[^\'\r\n]*\'|#[^\r\n]*|[\[\]]''', re.DOTALL
)


def code_of(text: str) -> str:
    """The text at the same length, with multi-line strings and what is within an array blanked: a line in them that
    looks like a header is not one."""
    out, depth = [], 0
    at = 0
    for m in TOKEN.finditer(text):
        within = depth > 0
        if m[0] == "[" and (within or text[text.rfind("\n", 0, m.start()) + 1 : m.start()].strip()):
            depth += 1
        elif m[0] == "]":
            depth = max(0, depth - 1)
        blank = within or m[0].startswith(('"""', "'''"))
        out += [text[at : m.start()], re.sub(r"[^\r\n]", " ", m[0]) if blank else m[0]]
        at = m.end()
    return "".join([*out, text[at:]])


# The section as the launcher's shell reads it: the header on a line of its own, then the version line.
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
    written = WRITTEN.search(code_of(text))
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
