from collections.abc import Collection

from blueprint.links import store as links
from blueprint.outline import store as outlines
from blueprint.outline.model import Outline
from blueprint.shared.reply import Partial
from blueprint.unit.store import Faulty, Repair, Units, by_hand_fix, revise_fix


def repair_hints(repairs: Collection[Repair], short_name: str) -> list[str]:
    # One sentence for each kind of repair that the units named in `faulty` need.
    hints = {Repair.REVISE: revise_fix(short_name, "<number>"), Repair.BY_HAND: by_hand_fix("<number>")}
    return [f"A unit in `faulty` with repair `{repair}`: {fix}" for repair, fix in hints.items() if repair in repairs]


def answered(
    fields: dict[str, object],
    short_name: str,
    units: Units,
    outline: Outline | Faulty,
    wrote: str | None = None,
    content_of: frozenset[str] = frozenset(),
    outline_content: bool = False,
    faulty_links: dict[str, Faulty] | None = None,
) -> dict[str, object] | Partial:
    # A reply computed from a file that is still faulty is partial (cli:D008); otherwise the fields go as they are.
    cause: dict[str, object] = {}
    # The order is the order of repair: a faulty outline refuses a unit placed in a section it declares.
    hint = [] if wrote is None else [f"{wrote} It was checked only against the files that could be read."]
    if isinstance(outline, Faulty):
        cause["faulty_outline"] = {"problems": outline.problems} | (
            {"content": outline.content} if outline_content else {}
        )
        # Each reply gives the reason that is true of it: only `record show` returns what is missing or misplaced.
        why = (
            "what is missing or misplaced may change"
            if wrote is None
            else "a unit placed in a section it declares is refused until then"
        )
        hint.append(
            f"{outlines.OUTLINE_FILE} is faulty, so the outline is the one the record's types give. Repair it "
            f"first, since {why}: {outlines.fix(short_name)}"
        )
    if units.faulty:
        cause["faulty"] = {
            number: {"problems": unit.problems, "repair": units.repair(number)}
            | ({"content": unit.content} if number in content_of else {})
            for number, unit in units.faulty.items()
        }
        hint += repair_hints({units.repair(number) for number in units.faulty}, short_name)
    if faulty_links:
        # Only `record show --links` reads the links files, so only it names a faulty one.
        cause["faulty_links"] = {
            number: {"file": links.relative(number), "problems": found.problems}
            for number, found in faulty_links.items()
        }
        hint.append(f"A unit in `faulty_links` has no links shown: {links.link_fix(short_name, '<number>')}")
    return Partial(fields | cause, " ".join(hint)) if cause else fields
