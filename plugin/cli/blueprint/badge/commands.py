import re
from collections import Counter
from pathlib import Path

from blueprint.badge.drawing import Colour, Part, badge
from blueprint.coverage import settings
from blueprint.coverage.measure import measure
from blueprint.links.model import UnitState
from blueprint.links.report import Report, report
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
PLAIN_BRANCH = re.compile(r"[\w./-]+", re.ASCII)
# From the start of the address: another host, or a folder of this machine, can have github.com in its path.
ON_GITHUB = re.compile(r"(?:[\w+]+://)?(?:[^/@]+@)?github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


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


def on_github(root: Path) -> str:
    url = repo.git(root, "remote", "get-url", "origin", allowed=(0, 2)).decode().strip()
    found = ON_GITHUB.match(url)
    if found is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "The address of the remote origin is not one on github.com, or there is no origin.",
            "The badges are drawn by GitHub Actions and kept on a branch there. Push the repository to GitHub first; "
            "when it is there and origin names it another way, such as by a host alias of ssh, give origin its "
            "github.com address.",
        )
    return found[1]


def default_branch(root: Path) -> str:
    # Not --short: that keeps remotes/ in front when a local branch or a tag is named origin/<the branch> too.
    answer = repo.git(root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", allowed=(0, 1))
    head = answer.decode().strip().removeprefix("refs/remotes/origin/")
    if not head:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "This clone does not know the default branch of origin, whose commits the badges follow.",
            "Run `git remote set-head origin --auto`, then this command again.",
        )
    if not PLAIN_BRANCH.fullmatch(head):
        # The name goes into the workflow, where YAML and GitHub's patterns give other characters a meaning.
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The default branch, {head!r}, has a character the workflow cannot take.",
            "Tell the user: the badges need a default branch named with letters, digits and . _ / - alone.",
        )
    return head


def setup(args: list[str]) -> dict[str, object]:
    parse(args, SETUP)
    root = repo.repo_root()
    if pin.read(root / pin.PIN_FILE) is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "This repository pins no Blueprint release, and the workflow runs the one it pins.",
            "Run `blueprint repo setup` first.",
        )
    address = f"https://github.com/{on_github(root)}/raw/badges"
    text = TEMPLATE.read_text(encoding="utf-8").replace("@branch@", default_branch(root))
    path = root / WORKFLOW
    held = path.read_bytes() if path.exists() else None
    own = held is not None and not held.startswith(MARK.encode())
    written = not own and held != text.encode()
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
