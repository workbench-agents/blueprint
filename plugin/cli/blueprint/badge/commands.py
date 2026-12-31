from collections import Counter
from pathlib import Path

from blueprint.badge.drawing import Colour, Part, badge
from blueprint.coverage import settings
from blueprint.coverage.measure import measure
from blueprint.links.model import UnitState
from blueprint.links.report import Report, report
from blueprint.repo import pin, workflow
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.tree import store as tree

SHOW = Usage("blueprint badge show")
SETUP = Usage("blueprint badge setup")
TEMPLATE = Path(__file__).with_name("workflow.yml")


def units(found: Report) -> dict[str, object]:
    # A stale unit's links file still says implemented or verified: it counts as stale alone, so the four add up.
    states = Counter(kept.links.state for kept in found.intact.values())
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
    if not settings.named(root / pin.PIN_FILE):
        return None
    measured = measure(root, found)
    shares = {"code": measured.code.share} | ({} if measured.tests is None else {"tests": measured.tests.share})
    text = ", ".join(f"{share}% {side}" for side, share in shares.items())
    # Always blue: some code needs no unit, so no share is the goal.
    return shares | {"svg": badge("spec coverage", [Part(text, Colour.BLUE)])}


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    root = repo.repo_root()
    found = report(root)
    return {"units": units(found), "spec": spec(root, found)}


def setup(args: list[str]) -> dict[str, object]:
    parse(args, SETUP)
    root = repo.repo_root()
    file = workflow.write(root, "blueprint-badges.yml", TEMPLATE)
    address = f"https://github.com/{workflow.on_github(root)}/raw/badges"
    readme = [f"[![Units]({address}/units.svg)]({tree.RECORDS_FOLDER})"]
    if settings.named(root / pin.PIN_FILE):
        readme.append(f"[![Spec coverage]({address}/spec.svg)]({tree.RECORDS_FOLDER})")
    return file | {"readme": readme}


COMMANDS = [
    Command(
        "badge",
        "show",
        "Return the badges for a README as SVG: how many units are planned, implemented, verified and stale, and how "
        "much of the code they cover.",
        show,
    ),
    Command(
        "badge",
        "setup",
        "Write the GitHub workflow that updates the badges on each merge to the default branch, and return the lines "
        "that show them in the README.",
        setup,
    ),
]
