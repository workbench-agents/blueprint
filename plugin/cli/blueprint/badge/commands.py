import re
from collections import Counter
from pathlib import Path

from blueprint.badge.drawing import Colour, Part, badge
from blueprint.coverage import settings
from blueprint.coverage.commands import show as coverage
from blueprint.links.commands import Report, report
from blueprint.links.model import UnitState
from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree

SHOW = Usage("blueprint badge show")
SETUP = Usage("blueprint badge setup")
WORKFLOW = Path(".github/workflows/blueprint-badges.yml")
TEMPLATE = Path(__file__).with_name("workflow.yml")
# The start of the template's first line. Without it, the file is the repository's own.
MARK = "# Blueprint wrote this file"
ON_GITHUB = re.compile(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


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


def spec(root: Path) -> dict[str, object] | None:
    # None until the repository says which files are its code.
    if not settings.named(root / pin.PIN_FILE):
        return None
    counted = coverage([])
    shares = {side: part["share"] for side in ("code", "tests") if isinstance(part := counted[side], dict)}
    text = ", ".join(f"{share}% {side}" for side, share in shares.items())
    # Always blue: some code needs no unit, so no share is the goal.
    return shares | {"svg": badge("spec coverage", [Part(text, Colour.BLUE)])}


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    root = repo.repo_root()
    with repo.file_errors_refused():
        return {"units": units(report(root)), "spec": spec(root)}


def on_github(root: Path) -> str:
    url = repo.git(root, "remote", "get-url", "origin", allowed=(0, 2)).decode().strip()
    found = ON_GITHUB.search(url)
    if found is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The remote origin is not a repository on GitHub: {url or 'there is none'}.",
            "The badges are drawn by GitHub Actions and kept on a branch there: push the repository there first.",
        )
    return found[1]


def default_branch(root: Path) -> str:
    head = repo.git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", allowed=(0, 1))
    if not head:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "This clone does not know the default branch of origin, whose commits the badges follow.",
            "Run `git remote set-head origin --auto`, then this command again.",
        )
    return head.decode().strip().removeprefix("origin/")


def setup(args: list[str]) -> dict[str, object]:
    parse(args, SETUP)
    root = repo.repo_root()
    with repo.file_errors_refused():
        if pin.read(root / pin.PIN_FILE) is None:
            raise RefusalError(
                ErrorCode.NOT_ALLOWED_NOW,
                "This repository pins no Blueprint release, and the workflow runs the one it pins.",
                "Run `blueprint repo setup` first.",
            )
        address = f"https://github.com/{on_github(root)}/raw/badges"
        text = TEMPLATE.read_text(encoding="utf-8").replace("@branch@", default_branch(root))
        path = root / WORKFLOW
        held = path.read_text(encoding="utf-8") if path.exists() else None
        own = held is not None and not held.startswith(MARK)
        written = not own and held != text
        if written:
            path.parent.mkdir(parents=True, exist_ok=True)
            repo.write_text(path, text)
        readme = [f"[![Units]({address}/units.svg)]({tree.RECORDS_FOLDER})"]
        if settings.named(root / pin.PIN_FILE):
            readme.append(f"[![Spec coverage]({address}/spec.svg)]({tree.RECORDS_FOLDER})")
    return {"file": str(path), "written": written, "own": own, "readme": readme}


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
