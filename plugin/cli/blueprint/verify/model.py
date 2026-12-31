from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from blueprint.links.model import Batch, OfUnit
from blueprint.shared.described import DescribedEnum
from blueprint.sync.model import CLAIM_LIMIT, within
from blueprint.sync.model import Mark as SyncMark

# Room for the full names of the tests a claim needs, with their files.
NOTE_LIMIT = 500
PROVEN_ABOUT = (
    "A proof would fail if the claim stopped being true, in any plain way, and an anchor carries the claim, unless it "
    "is of something absent or of what the tests check."
)
UNLINKED_ABOUT = (
    "The linked code does what the claim says, and there is a plain way for it to stop that no proof would catch, but "
    "the proofs and tests that are not linked would together catch every one. The note names those tests, with their "
    "file."
)
UNPROVEN_ABOUT = (
    "The linked code does what the claim says, and there is a plain way for it to stop that no test would catch, "
    "linked or not. What a test that is not linked would catch is a claim of its own, and unlinked. Also the mark when "
    "you cannot tell."
)
NEEDS_NO_TEST_ABOUT = (
    "The claim holds, and no test is worth asking for: only a text carries it, for an agent or for people, and an "
    "anchor is the line that says it; or it says that something does not exist, such as a command, a flag or a call to "
    "a model, and only a deliberate addition would end that. The note says which line was read, or what was searched "
    "and not found. A claim that a linked test proves is proven; a test that holds only a part of the text can be "
    "named here. One that a slip in a line already there could break is no such claim, such as 'a refusal writes "
    "nothing'."
)
UNANCHORED_ABOUT = (
    "Code could carry the claim, and none of the anchors does, whether or not its test is linked. It names no anchor; "
    "what an anchor does carry is a claim of its own."
)
NOT_CODE_ABOUT = (
    f"{SyncMark.NOT_CODE.about} It names no anchor and no proof, so one that a linked line of text says is "
    "needs_no_test instead. The note says which."
)
WRONG_LINK_ABOUT = (
    "A claim has no anchor though code could carry it, or its test is not linked, or a linked place serves no claim. "
    "Sync links the unit again."
)


class Mark(DescribedEnum):
    PROVEN = "proven", PROVEN_ABOUT
    UNLINKED = "unlinked", UNLINKED_ABOUT
    UNPROVEN = "unproven", UNPROVEN_ABOUT
    NEEDS_NO_TEST = "needs_no_test", NEEDS_NO_TEST_ABOUT
    UNANCHORED = "unanchored", UNANCHORED_ABOUT
    BROKEN = "broken", "The linked code does something else than the claim says."
    NOT_CODE = "not_code", NOT_CODE_ABOUT


class Verdict(DescribedEnum):
    # In the order they win: a unit gets the first that fits (verify-judge:D006).
    BROKEN = "broken", "A claim is not what the linked code does. Sync judges the unit again."
    WRONG_LINK = "wrong_link", WRONG_LINK_ABOUT
    UNPROVEN = (
        "unproven",
        "The link is right, and a claim has no proof. The unit stays implemented, and the claim is kept with it.",
    )
    VERIFIED = (
        "verified",
        "Every claim that code could carry is proven, or needs no test. The unit is recorded as verified.",
    )


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proof: str = Field(pattern=r"^P[1-9][0-9]*$", description="The proof, by its id in `verify show`.")
    breaks: Annotated[str, Field(json_schema_extra={"maxLength": CLAIM_LIMIT}), within(CLAIM_LIMIT)] = Field(
        description="A change to the code that would make the claim false and this test fail: which line, and to what."
    )


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: Annotated[str, Field(json_schema_extra={"maxLength": CLAIM_LIMIT}), within(CLAIM_LIMIT)] = Field(
        description="One thing of the title or the statement that can be true or false by itself, in a few words."
    )
    mark: Mark = Field(description=f"What the link makes of it. {Mark.described()}")
    anchors: list[str] = Field(
        default_factory=list, description="Each anchor whose lines carry the claim, by its id in `verify show`."
    )
    proofs: list[Proof] = Field(
        default_factory=list,
        description=f"Each proof that tests the claim. One at least when it is {Mark.PROVEN}; otherwise those that "
        "would catch it breaking in some way, or would once the link or the code is put right.",
    )
    note: Annotated[str, Field(json_schema_extra={"maxLength": NOTE_LIMIT}), within(NOTE_LIMIT)] | None = Field(
        default=None,
        description=f"What is missing or wrong, for any claim that is not {Mark.PROVEN}; for one that is "
        f"{Mark.NEEDS_NO_TEST}, what was read or searched.",
    )

    @model_validator(mode="after")
    def fits_its_mark(self) -> "Claim":
        if self.mark is Mark.PROVEN and not self.proofs:
            msg = f"a claim that is {self.mark} has a proof"
            raise ValueError(msg)
        if self.mark is not Mark.PROVEN and self.note is None:
            msg = f"a claim that is {self.mark} needs a note"
            raise ValueError(msg)
        if self.anchors and self.mark in {Mark.UNANCHORED, Mark.NOT_CODE}:
            msg = f"a claim that is {self.mark} has no anchors"
            raise ValueError(msg)
        if self.proofs and self.mark is Mark.NOT_CODE:
            msg = f"a claim that is {self.mark} has no proofs"
            raise ValueError(msg)
        return self


class Verification(OfUnit):
    seen: str = Field(min_length=1, description="The `seen` that `verify show` gave with the unit.")
    claims: list[Claim] = Field(min_length=1, description="Every claim of the unit's title and statement.")

    @property
    def used(self) -> set[str]:
        return {id_ for claim in self.claims for id_ in [*claim.anchors, *(proof.proof for proof in claim.proofs)]}


class Verifications(Batch[Verification]):
    # What `verify judge` takes.
    pass


def verdict_of(claims: list[Claim], idle: list[str]) -> Verdict:
    marks = {claim.mark for claim in claims}
    if Mark.BROKEN in marks:
        return Verdict.BROKEN
    if marks & {Mark.UNANCHORED, Mark.UNLINKED} or idle:
        return Verdict.WRONG_LINK
    return Verdict.UNPROVEN if Mark.UNPROVEN in marks else Verdict.VERIFIED
