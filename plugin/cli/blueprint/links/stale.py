from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from blueprint.links.code import fingerprint, lines_of
from blueprint.links.model import LinksFile, NewPlace, Place
from blueprint.unit.model import unit_revision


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


@dataclass
class Elsewhere:
    # Where a unit's place is looked for when its file does not hold it: under the file's new name, then in every
    # file changed since the unit was linked (links:D040). git is asked only then.
    root: Path
    renamed: Callable[[str], str | None] = lambda _: None
    changed: Callable[[], set[str]] = set
    # The fingerprint of every run of lines of a file, by the file and the length of the run: places share both.
    runs: dict[tuple[str, int], dict[str, list[int]]] = field(default_factory=dict)

    def found(self, place: Place) -> tuple[str, int, int] | None:
        # The one place in the changed files whose lines are the place's. Lines that stand in more than one are not
        # guessed at.
        size = place.end - place.start + 1
        found = [
            (file, start, start + size - 1)
            for file in sorted(self.changed() - {place.file})
            for start in self.runs_of(file, size).get(place.fingerprint, [])
        ]
        return found[0] if len(found) == 1 else None

    def runs_of(self, file: str, size: int) -> dict[str, list[int]]:
        if (file, size) not in self.runs:
            content = content_of(self.root, file) or []
            runs: dict[str, list[int]] = {}
            for first in range(len(content) - size + 1):
                runs.setdefault(fingerprint(content[first : first + size]), []).append(first + 1)
            self.runs[file, size] = runs
        return self.runs[file, size]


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


def found_in(content: list[bytes], place: Place) -> tuple[int, int] | None:
    # The range of the place's length whose lines have its fingerprint; the nearest to where it was when there are
    # several.
    size = place.end - place.start + 1
    starts = [
        first
        for first in range(1, len(content) - size + 2)
        if fingerprint(content[first - 1 : first - 1 + size]) == place.fingerprint
    ]
    if not starts:
        return None
    first = min(starts, key=lambda candidate: (abs(candidate - place.start), candidate))
    return first, first + size - 1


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


def stale_unit(
    elsewhere: Elsewhere,
    name: str,
    kept: LinksFile,
    ids: dict[str, str],
    faulty: set[str],
) -> dict[str, object] | None:
    # The unit as the reply shows it when it is stale (links:D004, D033), else None. ids holds the id of every unit
    # whose file can be read; faulty names those whose file is there and cannot be.
    places = [
        {"kind": kind.value}
        | place.model_dump(exclude={"fingerprint"}, exclude_none=True)
        | {"state": found[0].value, "now": None if found[1] is None else dict(zip(("file", "start", "end"), found[1]))}
        for kind, kept_places in ((Kind.ANCHOR, kept.anchors), (Kind.PROOF, kept.proofs))
        for place in kept_places
        if (found := place_state(elsewhere, place)) is not None
    ]
    reasons = {
        Reason(f"{place['kind']}_{place['state']}")
        for place in places
        if place["state"] in {PlaceState.CHANGED, PlaceState.LOST}
    }
    shown: dict[str, object] = {"unit": name, "state": kept.state.value}
    # Any other revision than the one kept counts, newer or older: the unit no longer reads as it was checked.
    now = ids.get(name)
    if now is not None and kept.revision is not None and unit_revision(now) != kept.revision:
        reasons.add(Reason.UNIT_REVISED)
        shown["revision"] = {"kept": kept.revision, "now": unit_revision(now)}
    # A cited unit that is gone counts as revised; one whose file cannot be read is faulty, not revised.
    cited = [
        {"unit": cited_name, "kept": was, "now": ids.get(cited_name)}
        for cited_name, was in sorted(kept.references.items())
        if cited_name not in faulty and ids.get(cited_name) != was
    ]
    if cited:
        reasons.add(Reason.CITED_UNIT_REVISED)
        shown["cited"] = cited
    if not reasons:
        return None
    return shown | {"reasons": [reason.value for reason in Reason if reason in reasons], "places": places}
