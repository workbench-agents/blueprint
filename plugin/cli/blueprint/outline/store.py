from pathlib import Path

from pydantic import ValidationError

from blueprint.outline.model import Outline
from blueprint.outline.places import Places, applied, problems, required_places
from blueprint.shared import repo
from blueprint.shared.reply import field_errors
from blueprint.topics.model import TypeName
from blueprint.unit.store import Faulty, as_far_as_read

OUTLINE_FILE = "outline.json"


def outline_file(folder: Path) -> Path:
    return folder / OUTLINE_FILE


def fix(short_name: str) -> str:
    return (
        "`blueprint outline schema` returns its schema. Send the whole outline, corrected, "
        f"to `blueprint outline revise {short_name}`."
    )


def read_outline(folder: Path, types: list[TypeName]) -> Outline | Faulty:
    path = outline_file(folder)
    if not path.exists():
        return Outline()
    data = path.read_bytes()
    try:
        # Strict, from the text, as for record.json and the units.
        outline = Outline.model_validate_json(data, strict=True)
    except ValidationError as error:
        return Faulty(field_errors(error), as_far_as_read(data))
    # A file changed by hand is held to the checks of outline revise as well.
    found = problems(types, outline)
    if found:
        return Faulty("; ".join(found), as_far_as_read(data))
    return outline


def places_of(outline: Outline | Faulty, types: list[TypeName]) -> Places:
    # A faulty outline does not block the record: its places are then those its types give it.
    return required_places(types) if isinstance(outline, Faulty) else applied(types, outline)


def write_outline(folder: Path, outline: Outline) -> None:
    repo.write_json(outline_file(folder), outline.stored())
