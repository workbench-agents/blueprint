from collections.abc import Collection
from pathlib import Path

from pydantic import ValidationError

from blueprint.links.model import LINKED_KINDS, LINKS_FILE, LINKS_FOLDER, LINKS_SUFFIX, LinksFile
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


def of_units(folder: Path, numbers: Collection[str]) -> tuple[dict[str, LinksFile], dict[str, Faulty]]:
    # The links of the units named that were linked, and the links files that cannot be read.
    sound: dict[str, LinksFile] = {}
    faulty: dict[str, Faulty] = {}
    for number in links_numbers(folder):
        if number in numbers and is_linked(number):
            found = read_links(links_file(folder, number))
            if isinstance(found, LinksFile):
                sound[number] = found
            else:
                faulty[number] = found
    return sound, faulty


def planned(numbers: list[str], linked: dict[str, LinksFile], *, system: bool) -> list[str]:
    # The units named that no code is linked to, one whose links file is damaged among them. Those of a system are
    # not counted, as most of them are carried out by the components beneath (links:D042).
    return [] if system else [number for number in numbers if is_linked(number) and number not in linked]


def link_fix(short_name: str, number: str) -> str:
    # A unit with no code yet needs no file, and has no anchor to send (links:C001).
    return (
        f"`blueprint unit link {short_name} --unit {number}` writes it anew when the unit has code: send the "
        f"unit's anchors and proofs without `fingerprint`, as far as `content` still shows them, or as the code "
        f"and its tests are now. With no code yet, it needs no links file: tell the user to remove {relative(number)}."
    )


def write_links(folder: Path, number: str, links: LinksFile) -> None:
    (folder / LINKS_FOLDER).mkdir(exist_ok=True)
    repo.write_json(links_file(folder, number), links.stored())
