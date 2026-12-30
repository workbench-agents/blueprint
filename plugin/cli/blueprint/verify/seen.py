import hashlib
from dataclasses import dataclass
from pathlib import Path

from blueprint.links.code import Located, content_of
from blueprint.links.model import LinksFile
from blueprint.links.report import InStep
from blueprint.shared import repo
from blueprint.unit.model import FINGERPRINT_LENGTH


def by_id(letter: str, places: list[Located]) -> dict[str, Located]:
    ordered = sorted(places, key=lambda place: (place.file, place.start, place.end))
    return {f"{letter}{index}": place for index, place in enumerate(ordered, 1)}


@dataclass(frozen=True)
class Linked:
    # A unit's link as the verifier sees it: each place has an id in place of its lines, so none is copied by hand,
    # and is at the lines its code is at now.
    held: InStep

    @property
    def links(self) -> LinksFile:
        return self.held.links

    @property
    def anchors(self) -> dict[str, Located]:
        return by_id("A", self.held.anchors)

    @property
    def proofs(self) -> dict[str, Located]:
        return by_id("P", self.held.proofs)

    @property
    def places(self) -> dict[str, Located]:
        return self.anchors | self.proofs

    @property
    def seen(self) -> str:
        # Changes with the wording, the cited units, and the code of any place, so a judgement of what was shown is
        # not taken for one of what stands there now. The lines are left out: code that only shifted is the same.
        held = [
            self.links.wording,
            sorted(self.links.references.items()),
            [(id_, place.place.fingerprint) for id_, place in self.places.items()],
        ]
        return hashlib.sha256(repo.json_text(held).encode()).hexdigest()[:FINGERPRINT_LENGTH]


def shown(root: Path, places: dict[str, Located]) -> dict[str, dict[str, str]]:
    # The name of a place is left out: it says what the place was linked for, which is what is to be judged.
    def text(place: Located) -> str:
        content = content_of(root, place.file)
        return "" if content is None else b"".join(content.cut(place.start, place.end)).decode(errors="replace")

    return {
        id_: {"at": f"{place.file}:{place.start}-{place.end}", "text": text(place)} for id_, place in places.items()
    }
