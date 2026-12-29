from contextlib import ExitStack
from pathlib import Path

from blueprint.links.commands import Report, report
from blueprint.links.model import LinksFile, UnitState
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.markdown import table
from blueprint.shared.reply import ErrorCode, Partial, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.tree import store as tree
from blueprint.unit import batch, linking, store
from blueprint.verify.model import Claim, Mark, Verdict, Verification, Verifications, verdict_of
from blueprint.verify.seen import Linked, shown

SCHEMA = Usage("blueprint verify schema")
SHOW = Usage(
    "blueprint verify show [<short_name>] [--unit <number>]...",
    positional="short_name",
    positional_optional=True,
    lists=frozenset({"unit"}),
)
JUDGE = Usage(
    "blueprint verify judge [--from <file>], with the judgement of each unit as JSON in the file, or on standard input",
    singles=frozenset({"from"}),
)
COLUMNS = ("Unit", "Verdict", "What is missing or wrong")


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {"schema": Verifications.model_json_schema(), "marks": Mark.table(), "verdicts": Verdict.table()}


def waiting(found: Report) -> dict[str, list[str]]:
    # The units a verifier has not confirmed, by record.
    units: dict[str, list[str]] = {}
    for name, links in found.intact.items():
        if links.state is UnitState.IMPLEMENTED and why_not(found, name) is None:
            short_name, _, number = name.partition(":")
            units.setdefault(short_name, []).append(number)
    return units


def why_not(found: Report, name: str) -> str | None:
    # Why a unit's link cannot be judged now, or None when it can.
    links = found.linked.get(name)
    if unread := [one for one in (name, *(links.references if links else ())) if found.unreadable(one)]:
        return f"{name} cannot be judged while a file of {', '.join(unread)} cannot be read"
    if links is None:
        return f"{name} is not linked: sync links a decision or a constraint first"
    if name not in found.intact:
        return f"{name} is stale: sync links it again first"
    return None


def show(args: list[str]) -> dict[str, object] | Partial:
    parsed = parse(args, SHOW)
    root = repo.repo_root()
    numbers = parsed.lists["unit"]
    if not parsed.positional:
        if numbers:
            raise RefusalError(ErrorCode.INVALID_INPUT, "--unit needs the record it is of.", f"Run it as: {SHOW.text}")
        found = report(root)
        return found.answer({"waiting": waiting(found)})
    with repo.file_errors_refused():
        folder = tree.find(root, parsed.positional)
        store.check_numbers(numbers)
        units = store.read_units(folder, store.unit_numbers(folder))
        for number in numbers:
            linking.check_present(folder, units, number)
        found = report(root)
        named = numbers or waiting(found).get(folder.name, [])
        wrong = [why for number in named if (why := why_not(found, f"{folder.name}:{number}"))]
        if wrong:
            raise RefusalError(
                ErrorCode.NOT_ALLOWED_NOW,
                f"{'; '.join(wrong)}.",
                "Leave them out, or put right what is said of each first.",
            )
        return found.answer({"units": [brief(root, found, folder, number) for number in dict.fromkeys(named)]})


def brief(root: Path, found: Report, folder: Path, number: str) -> dict[str, object]:
    name = f"{folder.name}:{number}"
    linked = Linked(found.intact[name])
    return {
        "unit": name,
        "seen": linked.seen,
        **wording(folder, number),
        "cites": {cited: wording(tree.find(root, short), of) for cited, short, of in split(linked.links)},
        "anchors": shown(root, linked.anchors),
        "proofs": shown(root, linked.proofs),
    }


def split(links: LinksFile) -> list[tuple[str, str, str]]:
    return [(name, name.partition(":")[0], name.partition(":")[2]) for name in sorted(links.references)]


def wording(folder: Path, number: str) -> dict[str, str]:
    # The why is left out: it claims nothing (links:D041).
    unit = store.read_units(folder, [number]).sound.get(number)
    return {} if unit is None else {"title": unit.title, "statement": unit.statement}


def check(found: Report, judged: list[Verification]) -> None:
    # Every fault of every unit is told at once, and then nothing is written.
    unfit = []
    wrong = []
    for one in judged:
        if why := why_not(found, one.unit):
            unfit.append(why)
            continue
        linked = Linked(found.intact[one.unit])
        if one.seen != linked.seen:
            unfit.append(f"{one.unit} is not as `verify show` gave it")
            continue
        anchors = {id_ for claim in one.claims for id_ in claim.anchors}
        wrong += [f"{one.unit} has no {id_}" for id_ in sorted(one.used - linked.places.keys())]
        wrong += [f"{one.unit}: {id_} is no anchor" for id_ in sorted(anchors & linked.proofs.keys())]
    if unfit or wrong:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW if unfit else ErrorCode.INVALID_INPUT,
            f"Nothing was recorded. {'; '.join([*unfit, *wrong])}.",
            "Read each unit named with `blueprint verify show <short_name> --unit <number>`, judge it as it is now, "
            "and send the judgement again. Leave out one that is stale, not linked or cannot be read.",
        )


def judge(args: list[str]) -> dict[str, object] | Partial:
    file = parse(args, JUDGE).singles.get("from")
    judged = read_model(Verifications, SCHEMA.text, "Nothing was recorded.", file=file).units
    root = repo.repo_root()
    with repo.file_errors_refused(), ExitStack() as locks:
        folders = batch.folders_of(root, {one.record for one in judged}, "Nothing was recorded.")
        for folder in folders.values():
            locks.enter_context(repo.locked(folder))
        found = report(root)
        check(found, judged)
        idle = {one.unit: idle_of(one, found) for one in judged}
        verdicts = {one.unit: verdict_of(one.claims, idle[one.unit]) for one in judged}
        written = batch.write([(folders[one.record], one.number, state_in(found, one, verdicts)) for one in judged])
        units = [answered(one, verdicts[one.unit], idle[one.unit], written[one.unit]) for one in judged]
    rows = [row(one, verdicts[one.unit], idle[one.unit]) for one in judged]
    return found.answer({"units": units, "to_fix": to_fix(verdicts), "table": table(COLUMNS, rows)})


def idle_of(judged: Verification, found: Report) -> list[str]:
    # The places no claim uses: each was linked for something it does not carry or prove.
    return [id_ for id_ in Linked(found.intact[judged.unit]).places if id_ not in judged.used]


def state_in(found: Report, judged: Verification, verdicts: dict[str, Verdict]) -> LinksFile:
    state = UnitState.VERIFIED if verdicts[judged.unit] is Verdict.VERIFIED else UnitState.IMPLEMENTED
    links = found.intact[judged.unit]
    # With no change of state nothing is written, so a place that shifted keeps the lines and the baseline it had.
    return found.linked[judged.unit] if links.state is state else links.model_copy(update={"state": state})


def open_claims(judged: Verification) -> list[Claim]:
    return [claim for claim in judged.claims if claim.mark not in {Mark.PROVEN, Mark.NOT_CODE}]


def answered(judged: Verification, verdict: Verdict, idle: list[str], written: bool) -> dict[str, object]:
    return {
        "unit": judged.unit,
        "verdict": verdict.value,
        "state": (UnitState.VERIFIED if verdict is Verdict.VERIFIED else UnitState.IMPLEMENTED).value,
        "written": written,
        "idle": idle,
        "open": [{"claim": claim.claim, "mark": claim.mark.value, "note": claim.note} for claim in open_claims(judged)],
    }


def to_fix(verdicts: dict[str, Verdict]) -> list[str]:
    # The units whose link or code is wrong, the most serious first.
    wrong = [Verdict.BROKEN, Verdict.WRONG_LINK]
    return sorted((unit for unit in verdicts if verdicts[unit] in wrong), key=lambda unit: wrong.index(verdicts[unit]))


def row(judged: Verification, verdict: Verdict, idle: list[str]) -> tuple[str, ...]:
    notes = [f"{claim.claim}: {claim.note}" for claim in open_claims(judged)]
    unused = [f"no claim uses {', '.join(idle)}"] if idle else []
    return judged.unit, verdict.value.replace("_", " "), "; ".join([*unused, *notes])


COMMANDS = [
    Command(
        "verify",
        "schema",
        "Return the schema of the JSON that `verify judge` takes, and what each mark and verdict means.",
        schema,
    ),
    Command(
        "verify",
        "show",
        "Return the units no verifier has confirmed, or for one record each unit with the text of its linked code and "
        "tests.",
        show,
    ),
    Command(
        "verify",
        "judge",
        "Give the link of each judged unit its verdict, and record the proven ones as verified.",
        judge,
    ),
]
