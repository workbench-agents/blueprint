from blueprint.coverage.measure import counted, measure, read
from blueprint.links import history
from blueprint.links.report import report
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command

SHOW = Usage("blueprint coverage show")
GAPS = Usage("blueprint coverage gaps [--since <commit>]", singles=frozenset({"since"}))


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
