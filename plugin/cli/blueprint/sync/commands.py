from pathlib import Path

from blueprint.links import batch, linking
from blueprint.links.code import content_of, located
from blueprint.links.impact import HighImpact, level
from blueprint.links.model import LinksFile, NewLinks, NewPlace, Place
from blueprint.links.report import Report
from blueprint.links.stale import Kind
from blueprint.record.loaded import Loaded
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.markdown import table
from blueprint.shared.reply import ErrorCode, RefusalError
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


def beyond(places: list[Place], others: list[Place]) -> list[Place]:
    # The places others does not hold. The same text in another file is the same place, moved; two copies are two.
    left = list(others)

    def held(place: Place, *, in_its_file: bool) -> bool:
        for other in left:
            if other.fingerprint == place.fingerprint and (other.file == place.file or not in_its_file):
                left.remove(other)
                return True
        return False

    elsewhere = [place for place in places if not held(place, in_its_file=True)]
    return [place for place in elsewhere if not held(place, in_its_file=False)]


def still_linked(root: Path, was: Place, new: list[NewPlace]) -> bool:
    # Whether every line of a place the unit had, blank ones aside, is in a place sent for it now: the place was split
    # or widened, or lies inside another.
    content = content_of(root, was.file)
    at = located(content, was, was.file)
    if content is None or at is None:
        return False
    lines = set(range(at.start, at.end + 1))
    for place in new:
        if place.file == was.file:
            lines -= set(range(place.start, place.end + 1))
    return not any(content.lines[number - 1].strip() for number in lines)


def kept_places(unit: str, found: Report, kind: Kind) -> list[Place]:
    # The places a linked unit has, each under the file its lines are in now, when they were found.
    if unit in found.intact:
        links = found.intact[unit].links
        return links.anchors if kind is Kind.ANCHOR else links.proofs
    return [
        one.place if one.now is None else one.place.model_copy(update={"file": one.now.file})
        for one in found.stale[unit].places
        if one.kind is kind
    ]


def changed_places(judged: Judgement, found: Report, new: LinksFile) -> dict[str, object]:
    # The places a linked unit gains and loses with the link sent.
    unit, root, sent = judged.unit, found.records[judged.record].root, places(judged.claims)
    anchors, proofs = kept_places(unit, found, Kind.ANCHOR), kept_places(unit, found, Kind.PROOF)

    def told(kind: str, places: list[Place]) -> list[dict[str, object]]:
        return [{"kind": kind, "file": place.file, "lines": place.lines, "name": place.name} for place in places]

    def lost(old: list[Place], other: list[Place], into: list[NewPlace]) -> list[Place]:
        return [place for place in beyond(old, other) if not still_linked(root, place, into)]

    return {
        "gained": told("anchor", beyond(new.anchors, anchors)) + told("proof", beyond(new.proofs, proofs)),
        "lost": told("anchor", lost(anchors, new.anchors, sent["anchors"]))
        + told("proof", lost(proofs, new.proofs, sent["proofs"])),
    }


def action_of(judged: Judgement, found: Report, new: LinksFile | None, approved: bool) -> Action:
    # A unit in step that was never linked is linked when the agent could tell at all; one with a link that a wrong one
    # would replace, only when it is sure and nothing changed since, or little depends on the unit (sync:D006). new is
    # what a unit in step would be linked to.
    if new is None:
        return Action.RAISE
    if approved:
        return Action.LINKED
    if found.never_linked(judged.unit):
        sure = judged.confidence is not Confidence.LOW
    else:
        little = judged.unit not in found.stale or not found.impact_of(judged.unit)
        sure = judged.confidence is Confidence.HIGH and little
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


def prepared(records: dict[str, Loaded], judged: list[Judgement]) -> dict[str, LinksFile]:
    # What each unit in step would be linked to, whether it is now or after the user agreed.
    found: dict[str, LinksFile] = {}
    refused = []
    for one in judged:
        record = records[one.record]
        try:
            if verdict_of(one.claims) is Verdict.IN_STEP:
                found[one.unit] = linking.prepared(record, one.number, NewLinks(**places(one.claims)))
            else:
                linking.linkable(record, one.number)
        except RefusalError as refusal:
            refused.append(RefusalError(refusal.code, f"{one.unit}: {refusal.message}", refusal.hint))
    if refused:
        raise batch.together("Nothing was linked.", refused)
    return found


def shown(judged: Judgement, action: Action, found: Report, new: LinksFile | None, written: bool) -> dict[str, object]:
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
    if new is not None and judged.unit in found.linked:
        fields |= changed_places(judged, found, new)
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
    # The units that wait for the user, in the order of the verdicts.
    order = list(Verdict)
    waiting = [one for one in judged if actions[one.unit] is not Action.LINKED]
    return [one.unit for one in sorted(waiting, key=lambda one: order.index(verdict_of(one.claims)))]


def judge(args: list[str]) -> dict[str, object]:
    parsed = parse(args, JUDGE)
    approved = parsed.lists["approved"]
    judged = read_model(Judgements, SCHEMA.text, "Nothing was linked.", file=parsed.singles.get("from")).units
    check_approved(judged, approved)
    root = repo.repo_root()
    with batch.judging(root, judged, "Nothing was linked.") as found:
        ready = prepared(found.records, judged)
        actions = {one.unit: action_of(one, found, ready.get(one.unit), one.unit in approved) for one in judged}
        # Before the write, as what a unit's impact was is told, and a unit just linked was never linked until now.
        lines = report_table(judged, actions, found)
        written = batch.write(found, {name: new for name, new in ready.items() if actions[name] is Action.LINKED})
        units = [
            shown(one, actions[one.unit], found, ready.get(one.unit), written.get(one.unit, False)) for one in judged
        ]
    return {"units": units, "to_decide": to_decide(judged, actions), "table": lines}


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
