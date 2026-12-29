from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from blueprint.coverage import settings
from blueprint.links.commands import Report, report
from blueprint.links.model import Place
from blueprint.links.stale import content_of
from blueprint.repo.pin import PIN_FILE
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError

SHOW = Usage("blueprint coverage show")


def files_of(root: Path, entries: list[str]) -> dict[str, set[str]]:
    # The files git holds that each entry names.
    failed = "git could not tell which files it holds"
    return {
        entry: set(
            repo.git(root, "ls-files", "-z", "--", entry, failed=failed).decode(errors="surrogateescape").split("\0")
        )
        - {""}
        for entry in entries
    }


def counted(root: Path, file: str) -> set[int]:
    # The lines that count: those not blank, of a file that is text. A comment counts, as telling it from code takes a
    # parser for each language.
    content = content_of(root, file) or []
    if any(b"\0" in line for line in content):
        return set()
    return {number for number, line in enumerate(content, 1) if line.strip()}


def lines_in(places: Iterable[Place]) -> dict[str, set[int]]:
    found: dict[str, set[int]] = defaultdict(set)
    for place in places:
        found[place.file].update(range(place.start, place.end + 1))
    return found


def share(covered: int, lines: int) -> dict[str, int]:
    # Rounded down, so 100 means every line.
    return {"share": 100 * covered // max(lines, 1), "covered": covered, "lines": lines}


def measured(root: Path, files: set[str], linked: dict[str, set[int]]) -> dict[str, object]:
    # The files with the most lines no unit covers come first; one with no line that counts is left out.
    rows = [
        (len(lines & linked.get(file, set())), len(lines), file) for file in files if (lines := counted(root, file))
    ]
    rows.sort(key=lambda row: (row[0] - row[1], row[2]))
    total = share(sum(row[0] for row in rows), sum(row[1] for row in rows))
    return total | {"files": [{"file": file} | share(covered, lines) for covered, lines, file in rows]}


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    root = repo.repo_root()
    with repo.file_errors_refused():
        wanted = settings.read(root / PIN_FILE)
    return count(root, wanted, report(root))


def count(root: Path, wanted: settings.Settings, found: Report) -> dict[str, object]:
    with repo.file_errors_refused():
        code, tests, left_out = (files_of(root, of) for of in (wanted.code, wanted.tests, wanted.leave_out))
        # A folder renamed or misspelled would drop out of the count without a word.
        if empty := [entry for entry, files in [*code.items(), *tests.items()] if not files]:
            raise RefusalError(
                ErrorCode.NOT_FOUND,
                f"[{settings.TABLE}] in {root / PIN_FILE} names what no file git holds matches: {', '.join(empty)}.",
                "Correct those entries, or add the files to git.",
            )
        left = set().union(*left_out.values())
        in_tests = set().union(*tests.values()) - left
        in_code = set().union(*code.values()) - left - in_tests
        # A stale unit covers nothing until it is synced: whether it still describes its code is not known.
        in_step = found.intact.values()
        anchors = lines_in(place for links in in_step for place in links.anchors)
        proofs = lines_in(place for links in in_step for place in links.proofs)
        return {
            "code": measured(root, in_code, anchors),
            "tests": measured(root, in_tests, proofs) if wanted.tests else None,
            "outside": sorted((anchors.keys() | proofs.keys()) - in_code - in_tests - left),
        }


COMMANDS = [
    Command(
        "coverage",
        "show",
        "Report how much of the code the units cover, and of the tests, in all and by file.",
        show,
    )
]
