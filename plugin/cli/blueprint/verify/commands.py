from collections.abc import Iterable
from pathlib import Path

from blueprint.links import batch
from blueprint.links.model import LinksFile, UnitState, Unproven
from blueprint.links.report import Report, report
from blueprint.record import store as records
from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.markdown import table
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.tree import store as tree
from blueprint.unit import store
from blueprint.verify import settings, trial
from blueprint.verify.breaks import Breaks, Result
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
TRY = Usage(
    "blueprint verify try [--from <file>], with the breaks as JSON in the file, or on standard input",
    singles=frozenset({"from"}),
)
COLUMNS = ("Unit", "Verdict", "What is missing or wrong")


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": Verifications.model_json_schema(),
        "marks": Mark.table(),
        "verdicts": Verdict.table(),
        "try": {"schema": Breaks.model_json_schema(), "results": Result.table()},
    }


def waiting(found: Report) -> dict[str, list[str]]:
    # The units whose link, as it is now, no verifier has judged right.
    return by_record(
        name
        for name, held in found.intact.items()
        if held.links.state is UnitState.IMPLEMENTED and not held.links.unproven
    )


def unproven(found: Report) -> dict[str, list[str]]:
    # The units judged, whose link is right and which have a claim with no proof (verify-judge:D008).
    return by_record(name for name, held in found.intact.items() if held.links.unproven)


def by_record(names: Iterable[str]) -> dict[str, list[str]]:
    units: dict[str, list[str]] = {}
    for name in names:
        short_name, _, number = name.partition(":")
        units.setdefault(short_name, []).append(number)
    return units


def why_not(found: Report, name: str) -> str | None:
    # Why a unit's link cannot be judged now, or None when it can.
    if found.never_linked(name):
        return f"{name} is not linked: sync links a decision or a constraint first"
    if name not in found.intact:
        return f"{name} is stale: sync links it again first"
    return None


def show(args: list[str]) -> dict[str, object]:
    parsed = parse(args, SHOW)
    root = repo.repo_root()
    numbers = parsed.lists["unit"]
    if not parsed.positional:
        if numbers:
            raise RefusalError(ErrorCode.INVALID_INPUT, "--unit needs the record it is of.", f"Run it as: {SHOW.text}")
        found = report(root)
        return {"waiting": waiting(found), "unproven": unproven(found)}
    records.check_short_name(parsed.positional)
    folder = tree.find(root, parsed.positional)
    store.check_numbers(numbers)
    for number in numbers:
        store.check_present(folder, store.unit_numbers(folder), number)
    found = report(root)
    named = numbers or waiting(found).get(folder.name, [])
    wrong = [why for number in named if (why := why_not(found, f"{folder.name}:{number}"))]
    if wrong:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"{'; '.join(wrong)}.",
            "Leave them out, or put right what is said of each first.",
        )
    return {"units": [brief(root, found, f"{folder.name}:{number}") for number in dict.fromkeys(named)]}


def brief(root: Path, found: Report, name: str) -> dict[str, object]:
    linked = Linked(found.intact[name])
    return {
        "unit": name,
        "seen": linked.seen,
        **wording(found, name),
        "cites": {cited: wording(found, cited) for cited in sorted(linked.links.references)},
        "anchors": shown(root, linked.anchors),
        "proofs": shown(root, linked.proofs),
    }


def wording(found: Report, name: str) -> dict[str, str]:
    # The why is left out: it claims nothing (links:D041).
    short_name, _, number = name.partition(":")
    unit = found.records[short_name].units.sound[number]
    return {"title": unit.title, "statement": unit.statement}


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
            "and send the judgement again. Leave out one that is stale or not linked.",
        )


def judge(args: list[str]) -> dict[str, object]:
    file = parse(args, JUDGE).singles.get("from")
    judged = read_model(Verifications, SCHEMA.text, "Nothing was recorded.", file=file).units
    root = repo.repo_root()
    with batch.judging(root, judged, "Nothing was recorded.") as found:
        check(found, judged)
        idle = {one.unit: idle_of(one, found) for one in judged}
        verdicts = {one.unit: verdict_of(one.claims, idle[one.unit]) for one in judged}
        written = batch.write(found, {one.unit: state_in(found, one, verdicts) for one in judged})
        units = [answered(one, verdicts[one.unit], idle[one.unit], written[one.unit]) for one in judged]
    rows = [row(one, verdicts[one.unit], idle[one.unit]) for one in judged]
    return {"units": units, "to_fix": to_fix(verdicts), "table": table(COLUMNS, rows)}


def try_(args: list[str]) -> dict[str, object]:
    file = parse(args, TRY).singles.get("from")
    breaks = read_model(Breaks, SCHEMA.text, trial.REFUSED, "'s `try`", file=file).breaks
    root = repo.repo_root()
    return {"breaks": trial.tried(root, settings.read(root / pin.PIN_FILE), breaks)}


def idle_of(judged: Verification, found: Report) -> list[str]:
    # The places no claim uses: each was linked for something it does not carry or prove.
    return [id_ for id_ in Linked(found.intact[judged.unit]).places if id_ not in judged.used]


def state_in(found: Report, judged: Verification, verdicts: dict[str, Verdict]) -> LinksFile:
    verdict = verdicts[judged.unit]
    state = UnitState.VERIFIED if verdict is Verdict.VERIFIED else UnitState.IMPLEMENTED
    # A link that is wrong is judged again once it is put right, so nothing is kept of it.
    kept = [Unproven(claim=claim.claim, note=claim.note or "") for claim in open_claims(judged)]
    judged_as = {"state": state, "unproven": kept if verdict is Verdict.UNPROVEN else []}
    links = found.intact[judged.unit].links
    # When nothing new was found nothing is written, so a place that moved keeps the file and the baseline it had.
    same = (links.state, links.unproven) == (state, judged_as["unproven"])
    return found.linked[judged.unit] if same else links.model_copy(update=judged_as)


def open_claims(judged: Verification) -> list[Claim]:
    return [claim for claim in judged.claims if claim.mark not in {Mark.PROVEN, Mark.NEEDS_NO_TEST, Mark.NOT_CODE}]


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
        "Return the schema of the JSON that `verify judge` takes, what each mark and verdict means, and in `try` the "
        "same for `verify try`.",
        schema,
    ),
    Command(
        "verify",
        "show",
        "Return the units that wait for a verifier and those with an unproven claim, or for one record each unit that "
        "waits, with the text of its linked code and tests.",
        show,
    ),
    Command(
        "verify",
        "try",
        "Make each break in a throwaway copy of the repository, run the tests named, and return whether they fail.",
        try_,
    ),
    Command(
        "verify",
        "judge",
        "Give the link of each judged unit its verdict, and record the units verified and the claims with no proof.",
        judge,
    ),
]
