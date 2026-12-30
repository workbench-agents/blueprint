from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from blueprint.coverage import settings
from blueprint.links import history
from blueprint.links.model import Place
from blueprint.links.report import Report, report
from blueprint.links.stale import content_of
from blueprint.repo.pin import PIN_FILE
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError

SHOW = Usage("blueprint coverage show")
GAPS = Usage("blueprint coverage gaps [--since <commit>]", singles=frozenset({"since"}))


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


@dataclass(frozen=True)
class Measured:
    # For each file, how many of its lines units cover, and how many count.
    files: dict[str, tuple[int, int]]

    def total(self) -> dict[str, int]:
        return share(sum(covered for covered, _ in self.files.values()), sum(lines for _, lines in self.files.values()))

    @property
    def share(self) -> int:
        return self.total()["share"]

    def fields(self) -> dict[str, object]:
        # The files with the most lines no unit covers come first.
        rows = sorted(self.files.items(), key=lambda row: (row[1][0] - row[1][1], row[0]))
        return self.total() | {"files": [{"file": file} | share(covered, lines) for file, (covered, lines) in rows]}


def measured(root: Path, files: set[str], linked: dict[str, set[int]]) -> Measured:
    # A file with no line that counts is left out.
    return Measured(
        {file: (len(lines & linked.get(file, set())), len(lines)) for file in files if (lines := counted(root, file))}
    )


@dataclass(frozen=True)
class Counted:
    # The files that count, and the lines of each that units cover.
    code: set[str]
    tests: set[str] | None
    left_out: set[str]
    anchors: dict[str, set[int]]
    proofs: dict[str, set[int]]


def read(root: Path, found: Report) -> Counted:
    wanted = settings.read(root / PIN_FILE)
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
    return Counted(
        in_code,
        in_tests if wanted.tests else None,
        left,
        lines_in(place for links in in_step for place in links.anchors),
        lines_in(place for links in in_step for place in links.proofs),
    )


@dataclass(frozen=True)
class Coverage:
    code: Measured
    tests: Measured | None
    # The files units are linked to that are not among those that count.
    outside: list[str]


def measure(root: Path, found: Report) -> Coverage:
    of = read(root, found)
    linked = of.anchors.keys() | of.proofs.keys()
    return Coverage(
        measured(root, of.code, of.anchors),
        None if of.tests is None else measured(root, of.tests, of.proofs),
        sorted(linked - of.code - (of.tests or set()) - of.left_out),
    )


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    root = repo.repo_root()
    with repo.file_errors_refused():
        found = measure(root, report(root))
        return {
            "code": found.code.fields(),
            "tests": None if found.tests is None else found.tests.fields(),
            "outside": found.outside,
        }


def stretches(lines: set[int], among: set[int]) -> list[dict[str, int]]:
    # The runs of the lines, where only lines that do not count, the blank ones, may stand between two of a run.
    runs: list[dict[str, int]] = []
    follows = False
    for line in sorted(among):
        if line not in lines:
            follows = False
        elif follows:
            runs[-1]["end"] = line
        else:
            runs.append({"start": line, "end": line})
            follows = True
    return runs


def gaps(args: list[str]) -> dict[str, object]:
    since = parse(args, GAPS).singles.get("since")
    root = repo.repo_root()
    with repo.file_errors_refused():
        found = read(root, report(root))
        changed = None if since is None else history.changed_lines(root, history.left(root, since), found.code)
        total = 0
        rows: list[dict[str, object]] = []
        for file in sorted(found.code if changed is None else changed):
            counts = counted(root, file)
            missing = counts - found.anchors.get(file, set())
            if changed is not None:
                missing &= changed[file]
            if missing:
                total += len(missing)
                rows.append({"file": file, "lines": len(missing), "stretches": stretches(missing, counts)})
        return {"lines": total, "files": rows}


COMMANDS = [
    Command(
        "coverage",
        "show",
        "Report how much of the code the units cover, and of the tests, in all and by file.",
        show,
    ),
    Command(
        "coverage",
        "gaps",
        "Return the stretches of code no unit covers, by file; --since keeps the lines changed since the branch left "
        "that commit.",
        gaps,
    ),
]
