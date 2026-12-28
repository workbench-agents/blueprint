from pathlib import Path

from pydantic import ValidationError

from blueprint.links.model import LINKED_KINDS, LINKS_FILE, LINKS_FOLDER, LINKS_SUFFIX, PLANNED, LinksFile
from blueprint.shared import repo
from blueprint.shared.reply import field_errors
from blueprint.unit.model import Kind
from blueprint.unit.store import Faulty, as_far_as_read

# Told when a links file still names a unit about to go: the unit's citation is revised away first, then the unit
# is linked again, which takes its references from what it cites now (links:D012).
RELINK = (
    f" A file in {LINKS_FOLDER} keeps the units its unit cited when it was linked: once that unit no longer cites "
    "them, `blueprint unit link <short_name> --unit <number>`, sent the anchors and proofs its links file holds, at "
    "the lines they are at now, writes its references anew."
)


def links_file(folder: Path, number: str) -> Path:
    return folder / LINKS_FOLDER / f"{number}{LINKS_SUFFIX}"


def relative(number: str) -> str:
    return f"{LINKS_FOLDER}/{number}{LINKS_SUFFIX}"


def is_linked(number: str) -> bool:
    return Kind(number[0]) in LINKED_KINDS


def links_numbers(folder: Path) -> list[str]:
    # The units the folder's links files are named after.
    found = folder / LINKS_FOLDER
    if not found.is_dir():
        return []
    return sorted(match[1] for path in found.iterdir() if (match := LINKS_FILE.fullmatch(path.name)) and path.is_file())


def read_links(path: Path) -> LinksFile | Faulty:
    data = path.read_bytes()
    try:
        # Strict, from the text, as for a unit: a file is held to the model exactly.
        return LinksFile.model_validate_json(data, strict=True)
    except ValidationError as error:
        return Faulty(field_errors(error), as_far_as_read(data))


def kept_for(folder: Path, numbers: list[str], system: bool) -> list[str]:
    # The units whose links are read: every one of a component's, and of a system's only those that were linked, as
    # most of them are carried out by the components beneath (links:D042).
    return [number for number in links_numbers(folder) if number in numbers] if system else numbers


def of_units(folder: Path, numbers: list[str]) -> tuple[dict[str, LinksFile], dict[str, Faulty]]:
    # The links of each decision and constraint named, and the files that cannot be read as one. A unit with no
    # file is planned, as its state is counted (blueprint:D023): validate reports the missing file.
    sound: dict[str, LinksFile] = {}
    faulty: dict[str, Faulty] = {}
    for number in numbers:
        if not is_linked(number):
            continue
        path = links_file(folder, number)
        found = read_links(path) if path.is_file() else PLANNED
        if isinstance(found, LinksFile):
            sound[number] = found
        else:
            faulty[number] = found
    return sound, faulty


def link_fix(short_name: str, number: str) -> str:
    # A unit with no code yet has no anchor to send, and no command writes its file: that repair is the user's
    # (links:C001).
    return (
        f"`blueprint unit link {short_name} --unit {number}` writes it anew when the unit has code: send the "
        f"unit's anchors and proofs, as far as {relative(number)} still shows them, or as the code and its tests "
        f"are now. With no code yet, no command writes it: tell the user that {relative(number)} needs a repair by "
        "hand, such as restoring it from git."
    )


def make_folder(folder: Path) -> None:
    # Made before a write that needs it, so a folder that cannot be made fails the write before anything changed.
    (folder / LINKS_FOLDER).mkdir(exist_ok=True)


def write_links(folder: Path, number: str, links: LinksFile) -> None:
    make_folder(folder)
    repo.write_json(links_file(folder, number), links.stored())


def write_planned(folder: Path, number: str) -> None:
    write_links(folder, number, PLANNED)
