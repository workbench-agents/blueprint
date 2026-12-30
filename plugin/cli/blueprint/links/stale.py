from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from pathlib import Path

from blueprint.links import history
from blueprint.links.code import fingerprint, lines_of
from blueprint.links.model import LinksFile, NewPlace, Place


class Kind(StrEnum):
    ANCHOR = "anchor"
    PROOF = "proof"


class PlaceState(StrEnum):
    # The states of a place that is not intact (links:D007).
    SHIFTED = "shifted"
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


def content_of(root: Path, file: str) -> list[bytes] | None:
    path = root / file
    return lines_of(path.read_bytes()) if path.is_file() and not path.is_symlink() else None


# Fewer lines than this say too little to tell where they went: the same line or two stands in many files.
SEARCHED_LINES = 3


@dataclass
class Elsewhere:
    # Where a unit's place is looked for when its file does not hold it: under the file's new name, then in the files
    # changed since the unit was linked (links:D040). git is asked only then.
    root: Path
    # The unit's links file, whose last commit is the baseline (links:D008); with none, no other file is looked in.
    links_path: str | None = None
    # history.changes, which the units of one check share.
    changes: Callable[[str], dict[str, str | None]] = lambda _: {}

    @cached_property
    def baseline(self) -> str | None:
        if self.links_path is None:
            return None
        history.check_full_history(self.root)
        return history.last_written(self.root, self.links_path)

    def renamed(self, file: str) -> str | None:
        # The name git gives the file now; None when it was deleted, or when there is no commit to tell from.
        return None if self.baseline is None else self.changes(self.baseline).get(file)

    def found(self, place: Place) -> tuple[str, int, int] | None:
        # The one place of the changed files, of the same kind of file, whose lines are the place's and were not there
        # before: a copy that stood there already is not where the lines went, and lines in two places are not guessed
        # at.
        if place.end - place.start + 1 < SEARCHED_LINES or self.baseline is None:
            return None
        suffix = Path(place.file).suffix
        found = [
            (file, *lines)
            for was, file in self.changes(self.baseline).items()
            if file is not None
            and Path(file).suffix == suffix
            and (hits := every_run(content_of(self.root, file) or [], place))
            and not every_run(history.lines_at(self.root, self.baseline, was), place)
            for lines in hits
        ]
        return found[0] if len(found) == 1 else None


def place_state(elsewhere: Elsewhere, place: Place) -> tuple[PlaceState, tuple[str, int, int] | None] | None:
    # What became of a place, and where it is now; None when its lines are where they were, as they were. A place
    # that is not is looked for by its fingerprint in its file (links:D006), then elsewhere.
    root = elsewhere.root
    file, start, end = place.key
    content = content_of(root, file)
    if content is not None and end <= len(content) and fingerprint(content[start - 1 : end]) == place.fingerprint:
        return None
    now_file = file if content is not None else elsewhere.renamed(file)
    content = content if now_file == file else (content_of(root, now_file) if now_file is not None else None)
    if now_file is not None and content is not None and (found := found_in(content, place)) is not None:
        return (PlaceState.MOVED if now_file != file else PlaceState.SHIFTED), (now_file, *found)
    if (moved := elsewhere.found(place)) is not None:
        return PlaceState.MOVED, moved
    return (PlaceState.LOST if content is None else PlaceState.CHANGED), None


def every_run(content: list[bytes], place: Place) -> list[tuple[int, int]]:
    # Each range of the place's length whose lines have its fingerprint.
    size = place.end - place.start + 1
    return [
        (first, first + size - 1)
        for first in range(1, len(content) - size + 2)
        if fingerprint(content[first - 1 : first - 1 + size]) == place.fingerprint
    ]


def found_in(content: list[bytes], place: Place) -> tuple[int, int] | None:
    # Where a file holds the place's lines; the nearest to where it was when there are several.
    return min(every_run(content, place), key=lambda lines: (abs(lines[0] - place.start), lines), default=None)


def shifted_since(root: Path, kept: LinksFile, kinds: dict[str, list[NewPlace]]) -> list[str]:
    # The places sent at the lines the unit's links file holds, whose code now stands elsewhere in its file
    # (links:D039). One whose lines now hold another place of its file and kind was read from the file as it is, such
    # as after two places swapped, unless it is sent under the name of the code that left. Git is not asked for the
    # new name of a file that is gone: a place in it is refused for that.
    held = {place.key: place for place in [*kept.anchors, *kept.proofs]}
    of_kind = {"anchors": kept.anchors, "proofs": kept.proofs}
    found = []
    for kind, sent in kinds.items():
        for index, place in enumerate(sent):
            was = held.get(place.key)
            if was is None:
                continue
            state = place_state(Elsewhere(root), was)
            if state is None or state[1] is None:
                continue
            there = fingerprint((content_of(root, place.file) or [])[place.start - 1 : place.end])
            here = [other for other in of_kind[kind] if (other.file, other.fingerprint) == (place.file, there)]
            if any(place.name == other.name or place.name != was.name for other in here):
                continue
            _, start, end = state[1]
            found.append(
                f"{kind}.{index}: the code linked at {place.file} lines {place.start} to {place.end} is now at lines "
                f"{start} to {end}"
            )
    return found


@dataclass(frozen=True)
class Strayed:
    # A place whose lines are not where its links file says, as they were, and where they are now, when they were found.
    kind: Kind
    place: Place
    state: PlaceState
    now: tuple[str, int, int] | None

    def shown(self) -> dict[str, object]:
        return (
            {"kind": self.kind.value}
            | self.place.model_dump(exclude={"fingerprint"}, exclude_none=True)
            | {
                "state": self.state.value,
                "now": None if self.now is None else dict(zip(("file", "start", "end"), self.now)),
            }
        )


@dataclass(frozen=True)
class Checked:
    # What the stale check found of a unit; with no reason, the unit is not stale (links:D004).
    strayed: list[Strayed]
    # Each cited unit reworded since, and whether it is gone.
    cited: dict[str, bool]
    reasons: list[Reason]


def checked(elsewhere: Elsewhere, name: str, kept: LinksFile, cites: set[str], wordings: dict[str, str]) -> Checked:
    # wordings holds that of every unit.
    strayed = [
        Strayed(kind, place, *found)
        for kind, places in ((Kind.ANCHOR, kept.anchors), (Kind.PROOF, kept.proofs))
        for place in places
        if (found := place_state(elsewhere, place)) is not None
    ]
    reasons = {
        Reason(f"{found.kind}_{found.state}")
        for found in strayed
        if found.state in {PlaceState.CHANGED, PlaceState.LOST}
    }
    # Citing another unit than when it was linked counts as a new wording: that unit's own would not be watched.
    if wordings[name] != kept.wording or cites != kept.references.keys():
        reasons.add(Reason.UNIT_REVISED)
    # A cited unit that is gone counts as revised.
    cited = {of: of not in wordings for of, was in sorted(kept.references.items()) if wordings.get(of) != was}
    if cited:
        reasons.add(Reason.CITED_UNIT_REVISED)
    return Checked(strayed, cited, [reason for reason in Reason if reason in reasons])
