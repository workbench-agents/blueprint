from pathlib import Path

from blueprint.links import code
from blueprint.links import store as links
from blueprint.links.model import LINKED_KINDS, LinksFile, NewLinks, UnitState
from blueprint.links.stale import shifted_since
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.unit import citations
from blueprint.unit.model import UnitFile
from blueprint.unit.store import Units, read_units, unit_numbers

# How a unit is linked, for `unit link` and `sync judge`. The caller holds the record's lock.


def check_present(folder: Path, units: Units, number: str) -> None:
    if number not in units.numbers:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {number}.",
            f"Its units: {', '.join(units.numbers) or 'none yet'}. "
            f"`blueprint unit create {folder.name} --kind <letter>` adds a new one.",
        )


def linkable(folder: Path, units: Units, number: str) -> UnitFile:
    check_present(folder, units, number)
    if number[0] not in LINKED_KINDS:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {number} of {folder.name} is a rejected approach, which no code carries out.",
            "Link a decision or a constraint instead.",
        )
    unit = units.sound.get(number)
    if unit is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The unit was not linked. {number}.json is faulty: {units.faulty[number].problems}",
            f"Repair the unit first. {units.fix(folder.name, number)}",
        )
    return unit


SHIFTED = (
    "The file changed since the unit was linked. Send each place with the lines its code is at now. If you mean what "
    "stands at the old lines, link them with one line more, above or below, first, then send them as they are."
)
NO_PLACE = (
    "An anchor or a proof is lines of a file git holds, outside a .links folder, counted from 1, not all empty, and "
    "found only once in the file. Name the lines the code or the test is on, with its path from the repository root, "
    "then send it again."
)


def check_places(root: Path, folder: Path, number: str, new: NewLinks) -> None:
    # Every place at fault is told at once.
    sent = {"anchors": new.anchors, "proofs": new.proofs}
    path = links.links_file(folder, number)
    kept = links.read_links(path) if path.is_file() else None
    shifted = shifted_since(root, kept, sent) if isinstance(kept, LinksFile) else []
    # What stands at the old lines of a place that shifted is not what was meant, so it is not judged too.
    moved = {told.partition(": ")[0] for told in shifted}
    wrong = [told for told in code.problems(root, sent) if told.partition(": ")[0] not in moved]
    if shifted or wrong:
        hints = [hint for hint, found in ((SHIFTED, shifted), (NO_PLACE, wrong)) if found]
        raise RefusalError(
            ErrorCode.INVALID_INPUT, f"The unit was not linked. {'; '.join([*shifted, *wrong])}.", " ".join(hints)
        )


def prepared(root: Path, folder: Path, number: str, new: NewLinks) -> LinksFile:
    # What the unit's links file will hold, or the refusal that says why it cannot. Nothing is written.
    unit = linkable(folder, read_units(folder, unit_numbers(folder)), number)
    check_places(root, folder, number, new)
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
    # What a verifier confirmed still holds when the same code is linked for the same wording (links:D030).
    confirmed = isinstance(kept, LinksFile) and kept.state is UnitState.VERIFIED and kept.confirms_as_much_as(linked)
    return linked.model_copy(update={"state": UnitState.VERIFIED}) if confirmed else linked


def write(folder: Path, number: str, new: LinksFile) -> bool:
    # Whether it wrote: a repeated call writes nothing, so the commit that last wrote the file stays its baseline
    # (links:D008).
    path = links.links_file(folder, number)
    written = not path.is_file() or path.read_bytes() != repo.json_text(new.stored()).encode()
    if written:
        links.write_links(folder, number, new)
    return written
