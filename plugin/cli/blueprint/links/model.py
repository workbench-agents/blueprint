import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from blueprint.record.model import SHORT_NAME_PATTERN
from blueprint.shared.described import DescribedEnum
from blueprint.unit.model import ID_PATTERN, NUMBER_PATTERN, Kind

# The units a links file is kept for (links:D013): a rejected approach is implemented by nothing.
LINKED_KINDS = frozenset({Kind.DECISION, Kind.CONSTRAINT})
LINKS_FOLDER = ".links"
LINKS_SUFFIX = ".links.json"
LINKS_FILE = re.compile(rf"({NUMBER_PATTERN})\.links\.json")
FINGERPRINT_PATTERN = r"^[0-9a-f]{16}$"
# A reference names the record always, as in auth:D003 (links:D012).
REFERENCE_PATTERN = rf"^{SHORT_NAME_PATTERN.strip('^$')}:{NUMBER_PATTERN}$"


class UnitState(DescribedEnum):
    PLANNED = "planned", "No code is linked to the unit yet."
    IMPLEMENTED = "implemented", "Code and proofs are linked to the unit; no verifier has confirmed them."
    VERIFIED = "verified", "A verifier confirmed that the proofs test the unit's claim."


class NewPlace(BaseModel):
    # An anchor or a proof as the agent gives it: lines from 1, both ends included, and a path from the repository
    # root (links:D015).
    model_config = ConfigDict(extra="forbid")

    file: str = Field(description="The file, by its path from the repository root with /, as in src/auth/login.py.")
    start: Annotated[int, Field(ge=1)] = Field(description="The first line, counted from 1.")
    end: Annotated[int, Field(ge=1)] = Field(description="The last line, included: the same as start for one line.")
    name: Annotated[str, Field(min_length=1)] | None = Field(
        default=None, description="What the lines are, such as the function or the test they hold."
    )

    @field_validator("file")
    @classmethod
    def from_the_root(cls, value: str) -> str:
        # A path from the repository root, with / (links:D015): no backslash, and no empty, . or .. segment.
        if "\\" in value or any(part in {"", ".", ".."} for part in value.split("/")):
            msg = "a path runs from the repository root with /, and has no empty, . or .. part"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def in_order(self) -> "NewPlace":
        if self.end < self.start:
            msg = "end comes before start"
            raise ValueError(msg)
        return self

    @property
    def key(self) -> tuple[str, int, int]:
        return self.file, self.start, self.end


class Place(NewPlace):
    # As it is stored: with the fingerprint of its lines, taken when the unit was linked (links:D010).
    fingerprint: Annotated[str, Field(pattern=FINGERPRINT_PATTERN)]


def distinct(places: list[NewPlace]) -> list[NewPlace]:
    seen: set[tuple[str, int, int]] = set()
    for place in places:
        if place.key in seen:
            msg = f"{place.file} lines {place.start} to {place.end} are given twice"
            raise ValueError(msg)
        seen.add(place.key)
    return places


class NewLinks(BaseModel):
    # What `unit link` takes: every anchor and proof of the unit, replacing those it had (links:D011).
    model_config = ConfigDict(extra="forbid")

    anchors: Annotated[list[NewPlace], Field(min_length=1), AfterValidator(distinct)] = Field(
        description="The lines of code that carry out the unit's claim: one at least."
    )
    proofs: Annotated[list[NewPlace], AfterValidator(distinct)] = Field(
        default_factory=list,
        description="The lines of the tests that prove the claim. A unit with none is linked, and reported as a gap.",
    )


class LinksFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: UnitState
    # The revision of the unit its code last matched, as a number: the file names no unit (links:D019).
    revision: Annotated[int, Field(ge=1)] | None
    anchors: list[Place]
    proofs: list[Place]
    # The revision of each unit the unit cites, as it was then (links:D012).
    references: dict[Annotated[str, Field(pattern=REFERENCE_PATTERN)], Annotated[str, Field(pattern=ID_PATTERN)]]

    @model_validator(mode="after")
    def fits_its_state(self) -> "LinksFile":
        # A planned unit's file has every field, its lists empty and no revision (links:D018); an implemented one
        # has a revision and at least one anchor (links:D014); a verified one also a proof the verifier confirmed.
        if self.state is UnitState.PLANNED:
            if self.revision is not None or self.anchors or self.proofs or self.references:
                msg = "a planned unit has no revision, anchors, proofs or references"
                raise ValueError(msg)
            return self
        if self.revision is None or not self.anchors:
            msg = f"an {self.state} unit has a revision and at least one anchor"
            raise ValueError(msg)
        if self.state is UnitState.VERIFIED and not self.proofs:
            msg = "a verified unit has at least one proof"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def references_match(self) -> "LinksFile":
        # The revision kept for auth:D003 is a revision of D003.
        wrong = [key for key, kept in self.references.items() if key.partition(":")[2] != kept.partition(".")[0]]
        if wrong:
            msg = f"the revision kept for {', '.join(wrong)} is of another unit"
            raise ValueError(msg)
        return self

    def stored(self) -> dict[str, object]:
        # Keys in a fixed order and places sorted, so a rewrite changes only what changed (links:D019).
        def places(found: list[Place]) -> list[dict[str, object]]:
            ordered = sorted(found, key=lambda place: place.key)
            return [place.model_dump(exclude_none=True) for place in ordered]

        return {
            "state": self.state.value,
            "revision": self.revision,
            "anchors": places(self.anchors),
            "proofs": places(self.proofs),
            "references": dict(sorted(self.references.items())),
        }

    def shown(self) -> dict[str, object]:
        # What `record show --links` returns: where the unit is carried out, with no fingerprint and no reference,
        # which only the stale check reads (record-show:D014). A place is as `unit link` takes it.
        def places(found: list[Place]) -> list[dict[str, object]]:
            ordered = sorted(found, key=lambda place: place.key)
            return [place.model_dump(exclude={"fingerprint"}, exclude_none=True) for place in ordered]

        return {
            "state": self.state.value,
            "revision": self.revision,
            "anchors": places(self.anchors),
            "proofs": places(self.proofs),
        }


PLANNED = LinksFile(state=UnitState.PLANNED, revision=None, anchors=[], proofs=[], references={})
