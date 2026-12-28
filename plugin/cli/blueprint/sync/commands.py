from contextlib import ExitStack
from pathlib import Path

from blueprint.links.commands import Report, report
from blueprint.links.impact import HighImpact, level
from blueprint.links.model import LinksFile, NewLinks
from blueprint.record import store as records
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.described import DescribedEnum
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
from blueprint.tree import store as tree
from blueprint.unit import linking, store

SCHEMA = Usage("blueprint sync schema")
JUDGE = Usage(
    "blueprint sync judge [--approved <short_name>:<number>]..., with the judgement of each unit as JSON on standard "
    "input",
    lists=frozenset({"approved"}),
)
COLUMNS = ("Unit", "Verdict", "Sure", "Impact", "Reason", "What happens")


def about(members: type[DescribedEnum]) -> dict[str, str]:
    return {member.value: member.about for member in members}


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": Judgements.model_json_schema(),
        "marks": about(Mark),
        "confidence": about(Confidence),
        "verdicts": about(Verdict),
        "actions": about(Action),
        "high_impact": about(HighImpact),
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


def together(refused: list[RefusalError]) -> RefusalError:
    # Every fault of every unit is told at once, and then nothing is written.
    codes = {refusal.code for refusal in refused}
    return RefusalError(
        codes.pop() if len(codes) == 1 else ErrorCode.INVALID_INPUT,
        f"Nothing was linked. {' '.join(refusal.message for refusal in refused)}",
        " ".join(dict.fromkeys(refusal.hint for refusal in refused)),
    )


def folders_of(root: Path, judged: list[Judgement]) -> dict[str, Path]:
    found: dict[str, Path] = {}
    refused = []
    for short_name in sorted({one.record for one in judged}):
        try:
            found[short_name] = tree.find(root, short_name)
            records.load(found[short_name])  # refused when the record cannot be used
        except RefusalError as refusal:
            refused.append(refusal)
    if refused:
        raise together(refused)
    return found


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
        raise together(refused)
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


def cell(text: str) -> str:
    # A | would end the cell, and a \\ before it would undo its escape.
    return text.replace("\\", "\\\\").replace("|", "\\|")


def table(judged: list[Judgement], actions: dict[str, Action], found: Report) -> str:
    # The table of the report (sync:D010), in Markdown.
    lines = [COLUMNS, tuple("---" for _ in COLUMNS)]
    for one in judged:
        because = [why.value.replace("_", " ") for why in found.impact_of(one.unit)]
        impact = "never linked" if found.never_linked(one.unit) else ", ".join(["high" if because else "low", *because])
        verdict = verdict_of(one.claims).value.replace("_", " ")
        lines.append((one.unit, verdict, one.confidence.value, impact, cell(one.reason), HAPPENS[actions[one.unit]]))
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def to_decide(judged: list[Judgement], actions: dict[str, Action]) -> list[str]:
    # The units that wait for the user, the most serious verdict first; those only to be linked last.
    order = list(Verdict)
    waiting = [one for one in judged if actions[one.unit] is not Action.LINKED]
    return [one.unit for one in sorted(waiting, key=lambda one: order.index(verdict_of(one.claims)))]


def write(folders: dict[str, Path], judged: list[Judgement], ready: dict[str, LinksFile]) -> dict[str, bool]:
    # Whether each unit's links file was written. A write that fails names the ones before it: a repeat is safe.
    written: dict[str, bool] = {}
    for one in judged:
        try:
            written[one.unit] = linking.write(folders[one.record], one.number, ready[one.unit])
        except OSError as error:
            raise RefusalError(
                ErrorCode.ENVIRONMENT,
                f"{one.unit} could not be written: {error}. Linked before it: {', '.join(written) or 'none'}.",
                "Make the file writable, then send the same judgement again: a unit linked already is left as it is.",
            ) from error
    return written


def judge(args: list[str]) -> dict[str, object] | Partial:
    approved = parse(args, JUDGE).lists["approved"]
    judged = read_model(Judgements, SCHEMA.text, "Nothing was linked.").units
    check_approved(judged, approved)
    root = repo.repo_root()
    with repo.file_errors_refused(), ExitStack() as locks:
        folders = folders_of(root, judged)
        for folder in folders.values():
            locks.enter_context(repo.locked(folder))
        ready = prepared(root, folders, judged)
        found = report(root)
        actions = {one.unit: action_of(one, found, ready.get(one.unit), one.unit in approved) for one in judged}
        # Before the write, as what a unit's impact was is told, and a unit just linked was never linked until now.
        lines = table(judged, actions, found)
        written = write(folders, [one for one in judged if actions[one.unit] is Action.LINKED], ready)
        units = [shown(one, actions[one.unit], found, written.get(one.unit, False)) for one in judged]
    fields: dict[str, object] = {"units": units, "to_decide": to_decide(judged, actions), "table": lines}
    return Partial(fields | found.cause, found.hint) if found.cause else fields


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
        "Give each unit judged on standard input its verdict, link the ones in step that may be, and return the table "
        "of the report.",
        judge,
    ),
]
