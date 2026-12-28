from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

from blueprint.links.commands import report
from blueprint.links.impact import HighImpact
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


def stale_units(root: Path) -> dict[str, list[str]]:
    # Each stale unit, with why its impact is high; no reason when it is low.
    found = report(root)
    fields = found.fields if isinstance(found, Partial) else found
    stale = fields["stale"]
    return {unit["unit"]: unit["impact"]["because"] for unit in stale} if isinstance(stale, list) else {}


def action_of(judged: Judgement, stale: dict[str, list[str]], approved: bool) -> Action:
    # A stale unit in step is linked without the user when the agent is sure and little depends on it; one never
    # linked, or not stale, when the agent could tell at all (sync:D006).
    if verdict_of(judged.claims) is not Verdict.IN_STEP:
        return Action.RAISE
    if approved:
        return Action.LINKED
    if judged.unit in stale:
        sure = judged.confidence is Confidence.HIGH and not stale[judged.unit]
    else:
        sure = judged.confidence is not Confidence.LOW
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
    # What each unit in step would be linked to, whether it is now or after the user agreed. Every fault of every unit
    # is told at once, and then nothing is written.
    found: dict[str, LinksFile] = {}
    refused: list[RefusalError] = []
    for one in judged:
        short_name, _, number = one.unit.partition(":")
        folder = folders[short_name]
        try:
            if verdict_of(one.claims) is Verdict.IN_STEP:
                found[one.unit] = linking.prepared(root, folder, number, NewLinks(**places(one.claims)))
            else:
                linking.linkable(folder, store.read_units(folder, store.unit_numbers(folder)), number)
        except RefusalError as refusal:
            refused.append(RefusalError(refusal.code, f"{one.unit}: {refusal.message}", refusal.hint))
    if refused:
        raise RefusalError(
            refused[0].code,
            f"Nothing was linked. {' '.join(refusal.message for refusal in refused)}",
            " ".join(dict.fromkeys(refusal.hint for refusal in refused)),
        )
    return found


def shown(judged: Judgement, action: Action, stale: dict[str, list[str]], written: bool) -> dict[str, object]:
    verdict = verdict_of(judged.claims)
    because = stale.get(judged.unit)
    fields: dict[str, object] = {
        "unit": judged.unit,
        "verdict": verdict.value,
        "action": action.value,
        "confidence": judged.confidence.value,
        "impact": None if because is None else {"level": "high" if because else "low", "because": because},
        "written": written,
        "not_proven": [claim.claim for claim in judged.claims if claim.mark is Mark.HOLDS and not claim.proofs],
        "not_anchored": [claim.claim for claim in judged.claims if claim.mark is Mark.HOLDS and not claim.anchors],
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


def rows(units: list[dict[str, object]], judged: list[Judgement]) -> Iterator[tuple[str, ...]]:
    for unit, one in zip(units, judged, strict=True):
        impact = unit["impact"]
        shown_impact = "not stale" if not isinstance(impact, dict) else ", ".join([impact["level"], *impact["because"]])
        yield (
            one.unit,
            str(unit["verdict"]).replace("_", " "),
            one.confidence.value,
            shown_impact.replace("_", " "),
            one.reason,
            {Action.LINKED: "linked", Action.ASK: "waits for the user", Action.RAISE: "the user decides"}[
                Action(str(unit["action"]))
            ],
        )


def table(units: list[dict[str, object]], judged: list[Judgement]) -> str:
    # The table of the report (sync:D010), in Markdown. A | in a cell would end it.
    lines = [COLUMNS, tuple("---" for _ in COLUMNS), *rows(units, judged)]
    return "\n".join(f"| {' | '.join(cell.replace('|', chr(92) + '|') for cell in line)} |" for line in lines)


def judge(args: list[str]) -> dict[str, object]:
    approved = parse(args, JUDGE).lists["approved"]
    judged = read_model(Judgements, SCHEMA.text, "Nothing was linked.").units
    check_approved(judged, approved)
    root = repo.repo_root()
    with repo.file_errors_refused(), ExitStack() as locks:
        folders = {name: tree.find(root, name) for name in sorted({one.unit.partition(":")[0] for one in judged})}
        for folder in folders.values():
            locks.enter_context(repo.locked(folder))
            records.load(folder)  # refused when the record cannot be used
        stale = stale_units(root)
        ready = prepared(root, folders, judged)
        units = []
        for one in judged:
            short_name, _, number = one.unit.partition(":")
            action = action_of(one, stale, one.unit in approved)
            linked = action is Action.LINKED
            units.append(
                shown(one, action, stale, linked and linking.write(folders[short_name], number, ready[one.unit]))
            )
    return {"units": units, "table": table(units, judged)}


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
