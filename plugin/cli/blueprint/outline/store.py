from pathlib import Path

from blueprint.outline.model import Outline
from blueprint.outline.places import problems
from blueprint.shared import repo
from blueprint.shared.stored import Faulty, as_far_as_read, read
from blueprint.topics.model import TypeName

OUTLINE_FILE = "outline.json"


def outline_file(folder: Path) -> Path:
    return folder / OUTLINE_FILE


def fix(short_name: str) -> str:
    return (
        "`blueprint outline schema` returns its schema. Send the whole outline, corrected from what `content` "
        f"holds, to `blueprint outline revise {short_name}`."
    )


def read_outline(folder: Path, types: list[TypeName]) -> Outline | Faulty:
    path = outline_file(folder)
    if not path.exists():
        return Outline()
    outline = read(Outline, path)
    if isinstance(outline, Faulty):
        return outline
    # A file changed by hand is held to the checks of outline revise as well.
    found = problems(types, outline)
    if found:
        return Faulty("; ".join(found), as_far_as_read(path.read_bytes()))
    return outline


def write_outline(folder: Path, outline: Outline) -> None:
    repo.write_json(outline_file(folder), outline.stored())
