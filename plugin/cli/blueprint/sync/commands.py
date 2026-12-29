from contextlib import ExitStack
from pathlib import Path

from blueprint.links.commands import Report, report
from blueprint.links.impact import HighImpact, level
from blueprint.links.model import LinksFile, NewLinks
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.markdown import table
from blueprint.shared.reply import ErrorCode, Partial, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.sync.model import (
    Action,
    Confidence,
    Judgement,
    Judgements,
    Mark,
    Verdict,
    places,
    verdict_of,
)
from blueprint.unit import batch, linking, store

SCHEMA = Usage("blueprint sync schema")
JUDGE = Usage(
    "blueprint sync judge [--approved <short_name>:<number>]... [--from <file>], with the judgement of each unit as "
    "JSON in the file, or on standard input",
    lists=frozenset({"approved"}),
    singles=frozenset({"from"}),
)
COLUMNS = ("Unit", "Verdict", "Sure", "Impact", "Reason", "What happens")


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": Judgements.model_json_schema(),
        "marks": Mark.table(),
        "confidence": Confidence.table(),
        "verdicts": Verdict.table(),
        "actions": Action.table(),
        "high_impact": HighImpact.table(),
    }


def only_moved(unit: str, found: Report, new: LinksFile) -> bool:
    # Whether the unit's code went to another file and the places sent hold all of what was linked, as it was.
    if unit not in {moved["unit"] for moved in found.moved}:
        return False
    kept = found.linked[unit]
    return all(
        {place.fingerprint for place in was} <= {place.fingerprint for place in now}
        for was, now in ((kept.anchors, new.anchors), (kept.proofs, new.proofs))
    )


def action_of(judged: Judgement, found: Report, new: LinksFile | None, approved: bool) -> Action:
    # A unit in step that was never linked is linked when the agent could tell at all; one with a link that a wrong one
    # would replace, only when it is sure and little depends on the unit, or its code only moved (sync:D006). new is
    # what a unit in step would be linked to.
    if new is None:
        return Action.RAISE
    if approved:
        return Action.LINKED
    if found.never_linked(judged.unit):
        sure = judged.confidence is not Confidence.LOW
    else:
        little = not found.impact_of(judged.unit) or only_moved(judged.unit, found, new)
        # A file that cannot be read may hold a unit that depends on this one.
        sure = judged.confidence is Confidence.HIGH and little and not found.cause
    return Action.LINKED if sure else Action.ASK


def check_approved(judged: list[Judgement], approved: list[str]) -> None:
    in_step = {one.unit for one in judged if verdict_of(one.claims) is Verdict.IN_STEP}
    wrong = [name for name in approved if name not in in_step]
    if wrong:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"Nothing was linked. --approved names {', '.join(wrong)}, which is not among the units judged in step.",
            "Name with --approved only a unit that is in step in the judgement sent, once the user agreed to link it.",
        )


def prepared(root: Path, folders: dict[str, Path], judged: list[Judgement]) -> dict[str, LinksFile]:
    # What each unit in step would be linked to, whether it is now or after the user agreed.
    found: dict[str, LinksFile] = {}
    refused = []
    for one in judged:
        folder = folders[one.record]
        try:
            if verdict_of(one.claims) is Verdict.IN_STEP:
                found[one.unit] = linking.prepared(root, folder, one.number, NewLinks(**places(one.claims)))
            else:
                units = store.read_units(folder, store.unit_numbers(folder))
                linking.linkable(folder, units, one.number)
        except RefusalError as refusal:
            refused.append(RefusalError(refusal.code, f"{one.unit}: {refusal.message}", refusal.hint))
    if refused:
        raise batch.together("Nothing was linked.", refused)
    return found


def shown(judged: Judgement, action: Action, found: Report, written: bool) -> dict[str, object]:
    held = [claim for claim in judged.claims if claim.mark is Mark.HOLDS]
    fields: dict[str, object] = {
        "unit": judged.unit,
        "verdict": verdict_of(judged.claims).value,
        "action": action.value,
        "confidence": judged.confidence.value,
        "impact": None if found.never_linked(judged.unit) else level(found.impact_of(judged.unit)),
        "written": written,
        "not_proven": [claim.claim for claim in held if not claim.proofs],
        "not_anchored": [claim.claim for claim in held if not claim.anchors],
    }
    unmet = [
        {"claim": claim.claim, "mark": claim.mark.value} | ({"meant": claim.meant} if claim.meant else {})
        for claim in judged.claims
        if claim.mark in {Mark.DIFFERS, Mark.NOT_BUILT}
    ]
    if unmet:
        fields["unmet"] = unmet
    if judged.proposal is not None:
        fields["proposal"] = judged.proposal.model_dump(exclude_none=True)
    return fields


HAPPENS = {Action.LINKED: "linked", Action.ASK: "waits for the user", Action.RAISE: "the user decides"}


def report_table(judged: list[Judgement], actions: dict[str, Action], found: Report) -> str:
    # The table of the report (sync:D010), in Markdown.
    rows = []
    for one in judged:
        because = [why.value.replace("_", " ") for why in found.impact_of(one.unit)]
        impact = "never linked" if found.never_linked(one.unit) else ", ".join(["high" if because else "low", *because])
        verdict = verdict_of(one.claims).value.replace("_", " ")
        rows.append((one.unit, verdict, one.confidence.value, impact, one.reason, HAPPENS[actions[one.unit]]))
    return table(COLUMNS, rows)


def to_decide(judged: list[Judgement], actions: dict[str, Action]) -> list[str]:
    # The units that wait for the user, the most serious verdict first; those only to be linked last.
    order = list(Verdict)
    waiting = [one for one in judged if actions[one.unit] is not Action.LINKED]
    return [one.unit for one in sorted(waiting, key=lambda one: order.index(verdict_of(one.claims)))]


def judge(args: list[str]) -> dict[str, object] | Partial:
    parsed = parse(args, JUDGE)
    approved = parsed.lists["approved"]
    judged = read_model(Judgements, SCHEMA.text, "Nothing was linked.", file=parsed.singles.get("from")).units
    check_approved(judged, approved)
    root = repo.repo_root()
    with repo.file_errors_refused(), ExitStack() as locks:
        folders = batch.folders_of(root, {one.record for one in judged}, "Nothing was linked.")
        for folder in folders.values():
            locks.enter_context(repo.locked(folder))
        ready = prepared(root, folders, judged)
        found = report(root)
        actions = {one.unit: action_of(one, found, ready.get(one.unit), one.unit in approved) for one in judged}
        # Before the write, as what a unit's impact was is told, and a unit just linked was never linked until now.
        lines = report_table(judged, actions, found)
        linked = [one for one in judged if actions[one.unit] is Action.LINKED]
        written = batch.write([(folders[one.record], one.number, ready[one.unit]) for one in linked])
        units = [shown(one, actions[one.unit], found, written.get(one.unit, False)) for one in judged]
    return found.answer({"units": units, "to_decide": to_decide(judged, actions), "table": lines})


COMMANDS = [
    Command(
        "sync",
        "schema",
        "Return the schema of the JSON that `sync judge` takes, and what each mark, verdict and action means.",
        schema,
    ),
    Command(
        "sync",
        "judge",
        "Give each judged unit its verdict, link the ones in step that may be, and return the table of the report.",
        judge,
    ),
]
