from collections import Counter
from pathlib import Path

from blueprint.badge.drawing import Colour, Part, badge
from blueprint.coverage import settings
from blueprint.coverage.commands import count
from blueprint.links.commands import Report, report
from blueprint.links.model import UnitState
from blueprint.repo.pin import PIN_FILE
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command

SHOW = Usage("blueprint badge show")


def units(found: Report) -> dict[str, object]:
    # A stale unit's links file still says implemented or verified: it counts as stale alone, so the four add up.
    states = Counter(kept.state for kept in found.intact.values())
    counts = {
        "planned": len(found.planned),
        "implemented": states[UnitState.IMPLEMENTED],
        "verified": states[UnitState.VERIFIED],
        "stale": len(found.stale),
    }
    colours = (Colour.GREY, Colour.BLUE, Colour.GREEN, Colour.RED if found.stale else Colour.GREY)
    parts = [Part(f"{number} {state}", colour) for (state, number), colour in zip(counts.items(), colours, strict=True)]
    return counts | {"svg": badge("units", parts)}


def spec(root: Path, found: Report) -> dict[str, object] | None:
    # None until the repository says which files are its code.
    path = root / PIN_FILE
    if not settings.named(path):
        return None
    counted = count(root, settings.read(path), found)
    shares = {side: part["share"] for side in ("code", "tests") if isinstance(part := counted[side], dict)}
    text = ", ".join(f"{share}% {side}" for side, share in shares.items())
    # Always blue: some code needs no unit, so no share is the goal.
    return shares | {"svg": badge("spec coverage", [Part(text, Colour.BLUE)])}


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    root = repo.repo_root()
    with repo.file_errors_refused():
        found = report(root)
        return {"units": units(found), "spec": spec(root, found)}


COMMANDS = [
    Command(
        "badge",
        "show",
        "Return the badges for a README as SVG: how many units are planned, implemented, verified and stale, and how "
        "much of the code they cover.",
        show,
    )
]
