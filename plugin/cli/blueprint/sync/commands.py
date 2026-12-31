from dataclasses import dataclass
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
    "blueprint sync judge [--approved <short_name>:<number>]... [--own-change <short_name>:<number>]... "
    "[--from <file>], with the judgement of each unit as JSON in the file, or on standard input",
    lists=frozenset({"approved", "own-change"}),
    singles=frozenset({"from"}),
)
LINKS = frozenset({Action.LINKED, Action.LET_THROUGH})
COLUMNS = ("Unit", "Verdict", "Sure", "Impact", "Reason", "What happens")


@dataclass(frozen=True)
class Flags:
    # The units named with each flag: approved on the user's word, own_change on the agent's (sync:D028).
    approved: list[str]
    own_change: list[str]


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
    # The places a linked unit gains and loses with the link sent, each with where its lines are now: nowhere for one
    # that was edited.
    unit, root, sent = judged.unit, found.records[judged.record].root, places(judged.claims)
    anchors, proofs = kept_places(unit, found, Kind.ANCHOR), kept_places(unit, found, Kind.PROOF)

    def told(kind: str, places: list[Place]) -> list[dict[str, object]]:
        found = [(place, located(content_of(root, place.file), place, place.file)) for place in places]
        return [
            {"kind": kind, "file": place.file, "start": at and at.start, "end": at and at.end}
            | {"lines": place.lines, "name": place.name}
            for place, at in found
        ]

    def lost(old: list[Place], other: list[Place], into: list[NewPlace]) -> list[Place]:
        return [place for place in beyond(old, other) if not still_linked(root, place, into)]

    return {
        "gained": told("anchor", beyond(new.anchors, anchors)) + told("proof", beyond(new.proofs, proofs)),
        "lost": told("anchor", lost(anchors, new.anchors, sent["anchors"]))
        + told("proof", lost(proofs, new.proofs, sent["proofs"])),
    }


def action_of(judged: Judgement, found: Report, new: LinksFile | None, flags: Flags) -> Action:
    # A unit in step that was never linked is linked when the agent could tell at all; one with a link that a wrong one
    # would replace, only when it is sure and nothing changed since, or little depends on the unit (sync:D006). new is
    # what a unit in step would be linked to.
    if new is None:
        return Action.RAISE
    if judged.unit in flags.approved:
        return Action.LINKED
    own = judged.unit in flags.own_change
    if found.never_linked(judged.unit):
        sure = judged.confidence is not Confidence.LOW
    else:
        little = judged.unit not in found.stale or not found.impact_of(judged.unit)
        # A test taken out of a file that is still there reads as an edited one, but proves nothing any more.
        lets = own and len(new.proofs) >= len(found.linked[judged.unit].proofs)
        sure = judged.confidence is Confidence.HIGH and (little or lets)
    if not sure:
        return Action.ASK
    return Action.LET_THROUGH if own else Action.LINKED


def reworded(found: Report, unit: str) -> bool:
    # Its title or its statement. A stale unit that only cites others than before is not.
    short_name, _, number = unit.partition(":")
    return found.records[short_name].units.sound[number].wording != found.linked[unit].wording


def check_own_changes(found: Report, flags: Flags) -> None:
    # The part of sync:D028 that the files can tell, as --own-change is the agent's word alone. A unit that is not stale
    # need not be reworded, so that the same call can be sent again. The user's word settles it for one approved too.
    wrong = []
    for name in flags.own_change:
        if name in flags.approved:
            continue
        if found.never_linked(name):
            wrong.append(f"{name} was never linked, and needs no flag")
        elif matters := [why for why in found.impact_of(name) if why is not HighImpact.PROOF_CHANGED]:
            wrong.append(f"the impact of {name} is high, and not for an edited test alone ({', '.join(matters)})")
        elif name in found.stale and not reworded(found, name):
            wrong.append(f"{name} was not reworded since it was linked")
    if wrong:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"Nothing was linked. --own-change does not fit: {'; '.join(wrong)}.",
            "Send the judgement again without --own-change for these. One that waits then is linked with --approved, "
            "once the user agreed.",
        )


def check_in_step(judged: list[Judgement], flag: str, named: list[str], hint: str) -> None:
    in_step = {one.unit for one in judged if verdict_of(one.claims) is Verdict.IN_STEP}
    wrong = [name for name in named if name not in in_step]
    if wrong:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"Nothing was linked. {flag} names {', '.join(wrong)}, which is not among the units judged in step.",
            f"Name with {flag} only a unit that is in step in the judgement sent, {hint}.",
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


HAPPENS = {
    Action.LINKED: "linked",
    Action.LET_THROUGH: "linked, a small change of the session's own",
    Action.ASK: "waits for the user",
    Action.RAISE: "the user decides",
}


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
    waiting = [one for one in judged if actions[one.unit] not in LINKS]
    return [one.unit for one in sorted(waiting, key=lambda one: order.index(verdict_of(one.claims)))]


def judge(args: list[str]) -> dict[str, object]:
    parsed = parse(args, JUDGE)
    flags = Flags(approved=parsed.lists["approved"], own_change=parsed.lists["own-change"])
    judged = read_model(Judgements, SCHEMA.text, "Nothing was linked.", file=parsed.singles.get("from")).units
    check_in_step(judged, "--approved", flags.approved, "once the user agreed to link it")
    check_in_step(judged, "--own-change", flags.own_change, "whose small change the session made itself")
    root = repo.repo_root()
    with batch.judging(root, judged, "Nothing was linked.") as found:
        ready = prepared(found.records, judged)
        check_own_changes(found, flags)
        actions = {one.unit: action_of(one, found, ready.get(one.unit), flags) for one in judged}
        # Before the write, as what a unit's impact was is told, and a unit just linked was never linked until now.
        lines = report_table(judged, actions, found)
        written = batch.write(found, {name: new for name, new in ready.items() if actions[name] in LINKS})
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
