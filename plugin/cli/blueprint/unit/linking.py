from pathlib import Path

from blueprint.links import code
from blueprint.links import store as links
from blueprint.links.model import LINKED_KINDS, LinksFile, NewLinks, UnitState
from blueprint.record.faults import refuse_damaged
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.unit import citations
from blueprint.unit.model import UnitFile
from blueprint.unit.store import Units, read_units, unit_file, unit_numbers

# How a unit is linked, for `unit link` and `sync judge`. The caller holds the record's lock.


def check_present(folder: Path, units: Units, number: str) -> None:
    if number not in units.numbers:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {number}.",
            f"Its units: {', '.join(units.numbers) or 'none yet'}. "
            f"`blueprint unit create {folder.name} --kind <letter>` adds a new one.",
        )


def linkable(root: Path, folder: Path, units: Units, number: str) -> UnitFile:
    check_present(folder, units, number)
    if number[0] not in LINKED_KINDS:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {number} of {folder.name} is a rejected approach, which no code carries out.",
            "Link a decision or a constraint instead.",
        )
    if number in units.faulty:
        refuse_damaged(root, {folder.name: [unit_file(folder, number)]})
    return units.sound[number]


NO_PLACE = (
    "An anchor or a proof is lines of a file git holds, outside a .links folder, counted from 1, not all empty, and "
    "found only once in the file. Name the lines the code or the test is on, with its path from the repository root, "
    "then send it again."
)


def check_places(root: Path, new: NewLinks) -> None:
    # Every place at fault is told at once.
    wrong = code.problems(root, {"anchors": new.anchors, "proofs": new.proofs})
    if wrong:
        raise RefusalError(ErrorCode.INVALID_INPUT, f"The unit was not linked. {'; '.join(wrong)}.", NO_PLACE)


def prepared(root: Path, folder: Path, number: str, new: NewLinks) -> LinksFile:
    # What the unit's links file will hold, or the refusal that says why it cannot. Nothing is written.
    unit = linkable(root, folder, read_units(folder, unit_numbers(folder)), number)
    check_places(root, new)
    references, unread = citations.wordings(root, folder, number)
    if unread:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The unit was not linked. Of the units it cites: {'; '.join(problem for problem, _ in unread)}.",
            f"{' '.join(dict.fromkeys(fix for _, fix in unread))} Then link it again.",
        )
    linked = LinksFile(
        state=UnitState.IMPLEMENTED,
        wording=unit.wording,
        anchors=code.taken(root, new.anchors),
        proofs=code.taken(root, new.proofs),
        references=references,
    )
    path = links.links_file(folder, number)
    kept = links.read_links(path) if path.is_file() else None
    # What a verifier found still holds when the same link is sent again (links:D030).
    if isinstance(kept, LinksFile) and kept.same_link(linked):
        return linked.model_copy(update={"state": kept.state, "unproven": kept.unproven})
    return linked


def write(folder: Path, number: str, new: LinksFile) -> bool:
    # Whether it wrote: a repeated call writes nothing, so the commit that last wrote the file stays its baseline
    # (links:D008).
    path = links.links_file(folder, number)
    written = not path.is_file() or path.read_bytes() != repo.json_text(new.stored()).encode()
    if written:
        links.write_links(folder, number, new)
    return written
