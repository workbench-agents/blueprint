from pathlib import Path

from blueprint.links import code
from blueprint.links import store as links
from blueprint.links.model import LINKED_KINDS, LinksFile, NewLinks, UnitState
from blueprint.record.faults import refusal
from blueprint.record.loaded import Loaded
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stored import Faulty
from blueprint.unit import citations
from blueprint.unit.model import UnitFile
from blueprint.unit.store import check_present, unit_file

# How a unit is linked, for `unit link` and `sync judge`. The caller holds the record's lock.


def linkable(record: Loaded, number: str) -> UnitFile:
    check_present(record.folder, record.numbers, number)
    if number[0] not in LINKED_KINDS:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {number} of {record.short_name} is a rejected approach, which no code carries "
            "out.",
            "Link a decision or a constraint instead.",
        )
    unit = record.unit(number)
    if isinstance(unit, Faulty):
        raise refusal(record.root, {record.short_name: [unit_file(record.folder, number)]})
    return unit


NO_PLACE = (
    "An anchor or a proof is lines of a file git holds, outside a .links folder, counted from 1, not all empty, and "
    "found only once in the file, and a proof starts at its test's first decorator and ends where the test does. Name "
    "the lines the code or the test is on, with its path from the repository root, then send it again."
)


def check_places(root: Path, new: NewLinks) -> None:
    # Every place at fault is told at once.
    wrong = code.problems(root, {"anchors": new.anchors, "proofs": new.proofs})
    if wrong:
        raise RefusalError(ErrorCode.INVALID_INPUT, f"The unit was not linked. {'; '.join(wrong)}.", NO_PLACE)


def prepared(record: Loaded, number: str, new: NewLinks) -> LinksFile:
    # What the unit's links file will hold, or the refusal that says why it cannot. Nothing is written.
    root = record.root
    unit = linkable(record, number)
    check_places(root, new)
    references, unread = citations.wordings(record, number)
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
    kept = record.links_of([number]).sound.get(number)
    # What a verifier found still holds when the same link is sent again (links:D030).
    if kept is not None and kept.same_link(linked):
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
