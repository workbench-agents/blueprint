from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from pathlib import Path

from blueprint.links import history
from blueprint.links.code import Content, Located, located
from blueprint.links.model import LinksFile, Place


class Kind(StrEnum):
    ANCHOR = "anchor"
    PROOF = "proof"


class PlaceState(StrEnum):
    # links:D007.
    INTACT = "intact"
    MOVED = "moved"
    CHANGED = "changed"
    LOST = "lost"


class Reason(StrEnum):
    # The closed list of why a unit is stale (links:D016).
    ANCHOR_CHANGED = "anchor_changed"
    ANCHOR_LOST = "anchor_lost"
    PROOF_CHANGED = "proof_changed"
    PROOF_LOST = "proof_lost"
    UNIT_REVISED = "unit_revised"
    CITED_UNIT_REVISED = "cited_unit_revised"


# Fewer lines than this say too little to tell where they went: the same line or two stands in many files.
SEARCHED_LINES = 3


@dataclass
class Elsewhere:
    # Where a unit's place is looked for when its file does not hold it: under the file's new name, then in the files
    # changed since the unit was linked (links:D040). git is asked only then.
    root: Path
    # The unit's links file, whose last commit is the baseline (links:D008).
    links_path: str
    # content_of and history.changes, whose answers the units of one check share.
    content: Callable[[str], Content | None]
    changes: Callable[[str], dict[str, str | None]]

    @cached_property
    def baseline(self) -> str | None:
        history.check_full_history(self.root)
        return history.last_written(self.root, self.links_path)

    def renamed(self, file: str) -> str | None:
        # The name git gives the file now; None when it was deleted, or when there is no commit to tell from.
        return None if self.baseline is None else self.changes(self.baseline).get(file)

    def found(self, place: Place) -> Located | None:
        # The one place of the changed files, of the same kind of file, whose lines are the place's and were not there
        # before: a copy that stood there already is not where the lines went, and lines in two places are not guessed
        # at.
        if place.lines < SEARCHED_LINES or self.baseline is None:
            return None
        suffix = Path(place.file).suffix
        found = [
            Located(place, file, start)
            for was, file in self.changes(self.baseline).items()
            if file is not None
            and Path(file).suffix == suffix
            and (content := self.content(file)) is not None
            and (starts := content.starts(place.fingerprint, place.lines))
            and not history.lines_at(self.root, self.baseline, was).starts(place.fingerprint, place.lines)
            for start in starts
        ]
        return found[0] if len(found) == 1 else None


@dataclass(frozen=True)
class Traced:
    # What became of a place, and where its lines are now, when they were found.
    kind: Kind
    place: Place
    state: PlaceState
    now: Located | None


def traced(elsewhere: Elsewhere, kind: Kind, place: Place) -> Traced:
    # A place is looked for by its fingerprint in its file (links:D006), then elsewhere.
    content = elsewhere.content(place.file)
    if (now := located(content, place, place.file)) is not None:
        return Traced(kind, place, PlaceState.INTACT, now)
    if content is None and (renamed := elsewhere.renamed(place.file)) is not None:
        content = elsewhere.content(renamed)
        now = located(content, place, renamed)
    if (now := now or elsewhere.found(place)) is not None:
        return Traced(kind, place, PlaceState.MOVED, now)
    return Traced(kind, place, PlaceState.LOST if content is None else PlaceState.CHANGED, None)


@dataclass(frozen=True)
class Checked:
    # What the stale check found of a unit; with no reason, the unit is not stale (links:D004).
    places: list[Traced]
    # Each cited unit reworded since, and whether it is gone.
    cited: dict[str, bool]
    reasons: list[Reason]


def checked(elsewhere: Elsewhere, name: str, kept: LinksFile, cites: set[str], wordings: dict[str, str]) -> Checked:
    # wordings holds that of every unit.
    places = [
        traced(elsewhere, kind, place)
        for kind, of in ((Kind.ANCHOR, kept.anchors), (Kind.PROOF, kept.proofs))
        for place in of
    ]
    reasons = {
        Reason(f"{found.kind}_{found.state}")
        for found in places
        if found.state in {PlaceState.CHANGED, PlaceState.LOST}
    }
    # Citing another unit than when it was linked counts as a new wording: that unit's own would not be watched.
    if wordings[name] != kept.wording or cites != kept.references.keys():
        reasons.add(Reason.UNIT_REVISED)
    # A cited unit that is gone counts as revised.
    cited = {of: of not in wordings for of, was in sorted(kept.references.items()) if wordings.get(of) != was}
    if cited:
        reasons.add(Reason.CITED_UNIT_REVISED)
    return Checked(places, cited, [reason for reason in Reason if reason in reasons])
