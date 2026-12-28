from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from blueprint.links.model import REFERENCE_PATTERN, NewPlace
from blueprint.shared.described import DescribedEnum
from blueprint.unit.model import Statement, Title, Why

CLAIM_LIMIT = 160
REASON_LIMIT = 300
DIFFERS_ABOUT = (
    "Someone who relied on the claim would do the wrong thing, or be wrong about what the code does. A detail or "
    "an exception the unit leaves out is no difference, while what it says stays true."
)
ASK_ABOUT = (
    "The unit is in step and not linked yet: ask the user, and send the same judgement again with --approved and "
    "the unit's name once they agree."
)


class Mark(DescribedEnum):
    HOLDS = "holds", "The code does what the claim says, or the thing it says is absent was looked for and not found."
    DIFFERS = "differs", DIFFERS_ABOUT
    NOT_BUILT = "not_built", "No code carries the claim out yet."
    NOT_CODE = (
        "not_code",
        "No code could: a rule for people, a setting outside the repository, or another system's work.",
    )


class Confidence(DescribedEnum):
    HIGH = "high", "The code was read for every claim, and the assertion of every proof."
    MEDIUM = "medium", "A claim rests on inference."
    LOW = "low", "It could not be told."


class Verdict(DescribedEnum):
    # In the order they win: a unit gets the first that fits (sync-judge:D005).
    CONFLICT = "conflict", "A claim differs, and nothing shows that it was meant. The user decides which side is wrong."
    REVISE = "revise", "A claim differs, and it was meant. The user decides on the new wording."
    NOT_BUILT = "not_built", "A claim has no code yet."
    IN_STEP = "in_step", "Every claim holds, apart from any that no code could carry out. Only such a unit is linked."
    NOT_CODE = "not_code", "No claim is one that code could carry out."


class Action(DescribedEnum):
    LINKED = "linked", "The unit is linked to the places sent."
    ASK = "ask", ASK_ABOUT
    RAISE = "raise", "The unit is not linked, and the user decides what changes. A stale unit stays stale until then."


def fits(value: str, limit: int) -> bool:
    return len(value) <= limit and bool(value.strip()) and value.isprintable()


def within(limit: int) -> AfterValidator:
    def check(value: str) -> str:
        if not fits(value, limit):
            msg = f"the text is one visible line of at most {limit} characters"
            raise ValueError(msg)
        return value.strip()

    return AfterValidator(check)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: Annotated[str, Field(json_schema_extra={"maxLength": CLAIM_LIMIT}), within(CLAIM_LIMIT)] = Field(
        description="One thing the unit's title or statement says that is true or false by itself, in a few words. It "
        "names each of its places in the links file."
    )
    mark: Mark = Field(description=f"What the code makes of the claim. {Mark.described()}")
    meant: Annotated[str, Field(json_schema_extra={"maxLength": REASON_LIMIT}), within(REASON_LIMIT)] | None = Field(
        default=None,
        description="For a claim that differs: what besides the code says that the difference was meant, such as the "
        "commit message, or a rule, a doc, another unit or a test changed to expect it. Left out when nothing does; a "
        "comment in the code says nothing.",
    )
    anchors: list[NewPlace] = Field(
        default_factory=list,
        description="For a claim that holds: the lines of code that carry it out. None for one about an "
        f"absence. A name of a place, at most {CLAIM_LIMIT} characters, comes before the claim in its name.",
    )
    proofs: list[NewPlace] = Field(
        default_factory=list, description="For a claim that holds: the tests that would fail if it broke."
    )

    @model_validator(mode="after")
    def fits_its_mark(self) -> "Claim":
        if self.meant is not None and self.mark is not Mark.DIFFERS:
            msg = f"meant is for a claim that {Mark.DIFFERS}"
            raise ValueError(msg)
        long = [
            place.name for place in [*self.anchors, *self.proofs] if place.name and not fits(place.name, CLAIM_LIMIT)
        ]
        if long:
            msg = f"the name of a place is one visible line of at most {CLAIM_LIMIT} characters"
            raise ValueError(msg)
        if (self.anchors or self.proofs) and self.mark is not Mark.HOLDS:
            msg = f"anchors and proofs are for a claim that {Mark.HOLDS}"
            raise ValueError(msg)
        return self


class Wording(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: Statement = Field(description="The unit's new statement: what was decided, not how the code does it.")
    title: Title | None = Field(default=None, description="Its new title, when that has to change.")
    why: Why | None = Field(default=None, description="Its new why, when the change made the old one untrue.")


class Judgement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit: str = Field(pattern=REFERENCE_PATTERN, description="The unit with its record, as in auth:D003.")
    confidence: Confidence = Field(description=f"How sure the judgement is. {Confidence.described()}")
    reason: Annotated[str, Field(json_schema_extra={"maxLength": REASON_LIMIT}), within(REASON_LIMIT)] = Field(
        description="Why, in a line, for the table of the report."
    )
    claims: Annotated[list[Claim], Field(min_length=1)] = Field(
        description="Every claim of the unit's title and statement."
    )
    proposal: Wording | None = Field(
        default=None,
        description="For a unit with a claim that differs: wording that would be true of the code. Needed when the "
        "difference was meant.",
    )

    @property
    def record(self) -> str:
        return self.unit.partition(":")[0]

    @property
    def number(self) -> str:
        return self.unit.partition(":")[2]

    @model_validator(mode="after")
    def fits_its_verdict(self) -> "Judgement":
        verdict = verdict_of(self.claims)
        if verdict is Verdict.REVISE and self.proposal is None:
            msg = f"{self.unit} is to be revised, so its new wording goes in proposal"
            raise ValueError(msg)
        if self.proposal is not None and verdict not in {Verdict.REVISE, Verdict.CONFLICT}:
            msg = f"{self.unit} has no claim that {Mark.DIFFERS}, so it takes no proposal"
            raise ValueError(msg)
        if verdict is Verdict.IN_STEP and not any(claim.anchors for claim in self.claims):
            msg = f"{self.unit} is in step, so at least one claim has an anchor"
            raise ValueError(msg)
        return self


def once(units: list[Judgement]) -> list[Judgement]:
    names = [judged.unit for judged in units]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        msg = f"judged twice: {', '.join(twice)}"
        raise ValueError(msg)
    return units


class Judgements(BaseModel):
    # What `sync judge` takes.
    model_config = ConfigDict(extra="forbid")

    units: Annotated[list[Judgement], Field(min_length=1), AfterValidator(once)] = Field(
        description="The judgement of each unit, one or more."
    )


def verdict_of(claims: list[Claim]) -> Verdict:
    marks = {claim.mark for claim in claims}
    if Mark.DIFFERS in marks:
        meant = all(claim.meant for claim in claims if claim.mark is Mark.DIFFERS)
        return Verdict.REVISE if meant else Verdict.CONFLICT
    if Mark.NOT_BUILT in marks:
        return Verdict.NOT_BUILT
    return Verdict.IN_STEP if Mark.HOLDS in marks else Verdict.NOT_CODE


def places(claims: list[Claim]) -> dict[str, list[NewPlace]]:
    # The anchors and the proofs of the unit, each named after its claim, or after both when two claims share it.
    found: dict[str, dict[tuple[str, int, int], list[str]]] = {"anchors": {}, "proofs": {}}
    for claim in claims:
        for kind, sent in (("anchors", claim.anchors), ("proofs", claim.proofs)):
            for place in sent:
                names = found[kind].setdefault(place.key, [])
                name = f"{place.name}: {claim.claim}" if place.name else claim.claim
                if name not in names:
                    names.append(name)
    return {
        kind: [
            NewPlace(file=file, start=start, end=end, name="; ".join(names)) for (file, start, end), names in of.items()
        ]
        for kind, of in found.items()
    }
