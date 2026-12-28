import hashlib
import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from blueprint.shared.described import DescribedEnum
from blueprint.topics.model import Topic


class Kind(DescribedEnum):
    DECISION = "D", "A decision: what was chosen, and why."
    CONSTRAINT = "C", "A constraint: what must hold, and why."
    REJECTED = "R", "A rejected approach: what was considered and not chosen, and why."


# One spelling for each number from 1: D001 and D0001 would otherwise be two files for one unit.
NUMBER_PATTERN = f"[{''.join(Kind)}](?:00[1-9]|0[1-9][0-9]|[1-9][0-9]{{2,}})"
UNIT_NUMBER = re.compile(NUMBER_PATTERN)
UNIT_NUMBER_SHAPE = (
    f"{', '.join(list(Kind)[:-1])} or {list(Kind)[-1]} and a number padded to three digits, such as {Kind.DECISION}003"
)
# The number, then the revision: two digits at least, from 01.
ID_PATTERN = rf"^{NUMBER_PATTERN}\.(?:0[1-9]|[1-9][0-9]+)$"
FIRST_REVISION = 1
# A SHA-256 cut to its first 16 hex characters, of a text or of lines of code (links:D017).
FINGERPRINT_LENGTH = 16

TITLE_LIMIT = 80
STATEMENT_LIMIT = 300
WHY_LIMIT = 300
# A text a little over its limit is still one decision. Only the limit itself is ever stated.
TOLERANCE_PERCENT = 10


def unit_id(number: str, revision: int) -> str:
    return f"{number}.{revision:02}"


def kind_order(number: str) -> tuple[int, int]:
    return list(Kind).index(Kind(number[0])), int(number[1:])


def within(limit: int) -> AfterValidator:
    def check(value: str) -> str:
        if len(value) > limit + limit * TOLERANCE_PERCENT // 100:
            # Pydantic's own max_length error, so the reply states the limit and the count the same way.
            raise PydanticCustomError(
                "string_too_long", "String should have at most {max_length} characters", {"max_length": limit}
            )
        if not value.strip() or not value.isprintable():
            msg = "the text has to be visible text on one line"
            raise ValueError(msg)
        return value

    return AfterValidator(check)


# Spaces at the edges of a text are dropped before it is counted, checked or stored.
TRIMMED = StringConstraints(strip_whitespace=True, min_length=1)


# The schema states the limit; the check behind it allows the tolerance.
Title = Annotated[str, TRIMMED, Field(json_schema_extra={"maxLength": TITLE_LIMIT}), within(TITLE_LIMIT)]
Statement = Annotated[str, TRIMMED, Field(json_schema_extra={"maxLength": STATEMENT_LIMIT}), within(STATEMENT_LIMIT)]
Why = Annotated[str, TRIMMED, Field(json_schema_extra={"maxLength": WHY_LIMIT}), within(WHY_LIMIT)]


# Told with the fields that may hold a link, so the agent learns the form before a refusal.
CITE = (
    "Cite another unit with a link: [[D003]] for one of this record, [[auth:D003]] for one of another. "
    "Plain auth:D003 is no citation; a link in backticks is an example and is not read."
)


class NewUnit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title = Field(description="The unit's title, as a person would say it.")
    statement: Statement = Field(description=f"What is decided, what must hold, or what was rejected. {CITE}")
    why: Why = Field(description=f"Why: the reason for the decision, the constraint or the rejection. {CITE}")
    of: str | None = Field(
        default=None,
        pattern=f"^{NUMBER_PATTERN}$",
        description=f"The unit of the same record this unit belongs to, by its number: {UNIT_NUMBER_SHAPE}.",
    )
    topic: Topic | None = Field(
        default=None,
        description="The topic of the record's outline this unit sits under; `blueprint record show` returns the "
        "outline. Left out for a unit with of, which sits where the unit it belongs to does.",
    )
    section: str | None = Field(
        default=None,
        description="A section of that topic: one the record's types require or the record declares.",
    )

    @field_validator("topic")
    @classmethod
    def not_with_of(cls, value: Topic | None, info: ValidationInfo) -> Topic | None:
        if value is not None and info.data.get("of") is not None:
            msg = "a unit with of sits where the unit it belongs to does, so it names no topic"
            raise ValueError(msg)
        return value

    @field_validator("section")
    @classmethod
    def with_its_topic(cls, value: str | None, info: ValidationInfo) -> str | None:
        # "topic" is absent when it failed its own check; its error is the one to report then.
        if value is not None and info.data.get("topic", Topic.PURPOSE) is None:
            msg = "a section is named with its topic"
            raise ValueError(msg)
        return value


class UnitFile(NewUnit):
    id: str = Field(pattern=ID_PATTERN)

    @property
    def number(self) -> str:
        return self.id.partition(".")[0]

    @property
    def kind(self) -> Kind:
        return Kind(self.id[0])

    @property
    def wording(self) -> str:
        # A fingerprint of what the unit claims, its title and its statement (links:D041). A new why claims nothing
        # else, and neither does another place in the outline.
        return hashlib.sha256(f"{self.title}\n{self.statement}".encode()).hexdigest()[:FINGERPRINT_LENGTH]

    def stored(self) -> dict[str, object]:
        return {"id": self.id} | self.model_dump(exclude={"id"}, exclude_none=True)
