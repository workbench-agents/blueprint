import hashlib
from dataclasses import dataclass
from pathlib import Path

from blueprint.links.model import LinksFile, Place
from blueprint.links.stale import content_of
from blueprint.shared import repo
from blueprint.unit.model import FINGERPRINT_LENGTH


def by_id(letter: str, places: list[Place]) -> dict[str, Place]:
    ordered = sorted(places, key=lambda place: place.key)
    return {f"{letter}{index}": place for index, place in enumerate(ordered, 1)}


@dataclass(frozen=True)
class Linked:
    # A unit's link as the verifier sees it: each place has an id in place of its lines, so none is copied by hand,
    # and is at the lines its code is at now.
    links: LinksFile

    @property
    def anchors(self) -> dict[str, Place]:
        return by_id("A", self.links.anchors)

    @property
    def proofs(self) -> dict[str, Place]:
        return by_id("P", self.links.proofs)

    @property
    def places(self) -> dict[str, Place]:
        return self.anchors | self.proofs

    @property
    def seen(self) -> str:
        # Changes with the wording, the cited units, and the code of any place, so a judgement of what was shown is
        # not taken for one of what stands there now. The lines are left out: code that only shifted is the same.
        held = [
            self.links.wording,
            sorted(self.links.references.items()),
            [(id_, place.fingerprint) for id_, place in self.places.items()],
        ]
        return hashlib.sha256(repo.json_text(held).encode()).hexdigest()[:FINGERPRINT_LENGTH]


def shown(root: Path, places: dict[str, Place]) -> dict[str, dict[str, str]]:
    # The name of a place is left out: it says what the place was linked for, which is what is to be judged.
    return {
        id_: {
            "at": f"{place.file}:{place.start}-{place.end}",
            "text": b"".join((content_of(root, place.file) or [])[place.start - 1 : place.end]).decode(
                errors="replace"
            ),
        }
        for id_, place in places.items()
    }
