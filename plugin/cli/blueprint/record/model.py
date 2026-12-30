import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from blueprint.shared.text import TRIMMED
from blueprint.topics.model import TypeName
from blueprint.unit.model import Kind

SCHEMA_VERSION = 1
# One pattern for every place a short name is taken, and it bounds the length: the name becomes a folder.
SHORT_NAME_PATTERN = r"^[a-z][a-z0-9-]{0,39}$"
SHORT_NAME = re.compile(SHORT_NAME_PATTERN)
SHORT_NAME_SHAPE = "at most 40 lowercase letters, digits and hyphens, starting with a letter"
SYSTEM = TypeName.SYSTEM

ShortName = Annotated[str, Field(pattern=SHORT_NAME_PATTERN)]


class NewRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, TRIMMED] = Field(max_length=80, description="The record's title, as a person would say it.")
    short_name: ShortName = Field(
        description=f"{SHORT_NAME_SHAPE.capitalize()}. Names the record's folder and prefixes "
        f"a reference to one of its units from outside the record, as in auth:{Kind.DECISION}003.",
    )
    types: list[TypeName] = Field(
        min_length=1,
        description="The record's types. Its required topics are those of all its types together.",
    )

    @field_validator("name")
    @classmethod
    def readable(cls, value: str) -> str:
        if not value.strip() or not value.isprintable():
            msg = "a name is visible text on one line"
            raise ValueError(msg)
        return value

    @field_validator("types")
    @classmethod
    def no_repeats[T: str](cls, value: list[T]) -> list[T]:
        if len(set(value)) != len(value):
            msg = "a name is listed twice"
            raise ValueError(msg)
        return value


class RecordFile(NewRecord):
    schema_version: int = Field(ge=1, le=SCHEMA_VERSION)
    next_number: dict[Kind, Annotated[int, Field(ge=1)]]

    @field_validator("next_number")
    @classmethod
    def every_kind_has_a_counter(cls, value: dict[Kind, int]) -> dict[Kind, int]:
        missing = [kind.value for kind in Kind if kind not in value]
        if missing:
            msg = f"no counter for {', '.join(missing)}"
            raise ValueError(msg)
        return value
