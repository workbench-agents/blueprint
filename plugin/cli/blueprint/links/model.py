import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from blueprint.record.model import SHORT_NAME_PATTERN
from blueprint.shared.described import DescribedEnum
from blueprint.unit.model import FINGERPRINT_LENGTH, NUMBER_PATTERN, Kind

# The units that can have a links file (links:D013): a rejected approach is implemented by nothing.
LINKED_KINDS = frozenset({Kind.DECISION, Kind.CONSTRAINT})
LINKS_FOLDER = ".links"
LINKS_SUFFIX = ".links.json"
LINKS_FILE = re.compile(rf"({NUMBER_PATTERN})\.links\.json")
FINGERPRINT_PATTERN = rf"^[0-9a-f]{{{FINGERPRINT_LENGTH}}}$"
Fingerprint = Annotated[str, Field(pattern=FINGERPRINT_PATTERN)]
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
    fingerprint: Fingerprint


def distinct(places: list[NewPlace]) -> list[NewPlace]:
    seen: set[tuple[str, int, int]] = set()
    for place in places:
        if place.key in seen:
            msg = f"{place.file} lines {place.start} to {place.end} are given twice"
            raise ValueError(msg)
        seen.add(place.key)
    return places


def in_order(places: list[Place], without: set[str] | None = None) -> list[dict[str, object]]:
    ordered = sorted(places, key=lambda place: place.key)
    return [place.model_dump(exclude=without, exclude_none=True) for place in ordered]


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


class Unproven(BaseModel):
    # A claim of the unit that a verifier found no proof for, and what is missing (links:D045).
    model_config = ConfigDict(extra="forbid")

    claim: Annotated[str, Field(min_length=1)]
    note: Annotated[str, Field(min_length=1)]


class LinksFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: UnitState
    # The wording of the unit its code last matched, by its fingerprint (links:D041).
    wording: Fingerprint
    anchors: list[Place]
    proofs: list[Place]
    # The wording of each unit the unit cites, as it was then (links:D012).
    references: dict[Annotated[str, Field(pattern=REFERENCE_PATTERN)], Fingerprint]
    unproven: list[Unproven] = Field(default_factory=list)

    @field_validator("state")
    @classmethod
    def of_a_linked_unit(cls, value: UnitState) -> UnitState:
        # A unit gets its file when it is linked (links:D013).
        if value is UnitState.PLANNED:
            msg = "a planned unit has no links file"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def fits_its_state(self) -> "LinksFile":
        # A linked unit has at least one anchor (links:D014), and a verified one also a proof the verifier confirmed.
        if not self.anchors:
            msg = f"a unit that is {self.state} has at least one anchor"
            raise ValueError(msg)
        if self.state is UnitState.VERIFIED and not self.proofs:
            msg = "a verified unit has at least one proof"
            raise ValueError(msg)
        if self.state is UnitState.VERIFIED and self.unproven:
            msg = "a verified unit has no unproven claim"
            raise ValueError(msg)
        return self

    def same_link(self, other: "LinksFile") -> bool:
        # Whether both tie the same wording, and that of the same cited units, to the same lines of the same files,
        # whatever the places are named. The same text elsewhere is other code.
        def told(links: "LinksFile") -> tuple[object, ...]:
            return links.wording, links.references, *(in_order(of, {"name"}) for of in (links.anchors, links.proofs))

        return told(self) == told(other)

    def stored(self) -> dict[str, object]:
        # Keys in a fixed order and places sorted, so a rewrite changes only what changed (links:D019).
        return {
            "state": self.state.value,
            "wording": self.wording,
            "anchors": in_order(self.anchors),
            "proofs": in_order(self.proofs),
            "references": dict(sorted(self.references.items())),
        } | self.found_unproven()

    def shown(self) -> dict[str, object]:
        # What `record show --links` returns: where the unit is carried out, with no fingerprint, wording or reference,
        # which only the stale check reads (record-show:D014). A place is as `unit link` takes it.
        return {
            "state": self.state.value,
            "anchors": in_order(self.anchors, without={"fingerprint"}),
            "proofs": in_order(self.proofs, without={"fingerprint"}),
        } | self.found_unproven()

    def found_unproven(self) -> dict[str, object]:
        # Left out when there is none, as for most units.
        return {"unproven": [claim.model_dump() for claim in self.unproven]} if self.unproven else {}
