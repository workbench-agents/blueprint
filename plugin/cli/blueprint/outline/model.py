from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from blueprint.record.model import SHORT_NAME_PATTERN, SHORT_NAME_SHAPE
from blueprint.shared.text import TRIMMED, within
from blueprint.topics.model import Topic
from blueprint.unit.model import WHY_LIMIT

# A section's description and a mark's reason are held to the limit of a unit's why.
Line = Annotated[str, TRIMMED, Field(json_schema_extra={"maxLength": WHY_LIMIT}), within(WHY_LIMIT)]
SectionName = Annotated[str, Field(pattern=SHORT_NAME_PATTERN)]


def place_name(topic: Topic, section: str | None) -> str:
    return topic.value if section is None else f"{topic.value} / {section}"


def refuse_twice(what: str, names: list[str]) -> None:
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        msg = f"{what} more than once: {', '.join(twice)}"
        raise ValueError(msg)


class DeclaredSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: Topic = Field(description="The topic it sits under: one the record's types require.")
    section: SectionName = Field(description=f"Its name, {SHORT_NAME_SHAPE}. A unit names it in its section field.")
    description: Line = Field(description="What a unit in this section addresses.")


class NotApplicable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: Topic = Field(description="The topic marked, or the topic of the section marked.")
    section: SectionName | None = Field(
        default=None,
        description="A section the record's types require under the topic. Left out, the mark is on the topic "
        "and covers its sections too.",
    )
    reason: Line = Field(description="Why the record has nothing to say here.")


class Outline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declared_sections: list[DeclaredSection] = Field(
        default=[],
        description="The record's own sections, each under a topic. The sections its types require are not here.",
    )
    not_applicable: list[NotApplicable] = Field(
        default=[],
        description="The required topics and required sections that do not apply to this record, each with a reason.",
    )

    @field_validator("declared_sections")
    @classmethod
    def declared_once(cls, value: list[DeclaredSection]) -> list[DeclaredSection]:
        refuse_twice("declared", [place_name(declared.topic, declared.section) for declared in value])
        return value

    @field_validator("not_applicable")
    @classmethod
    def marked_once(cls, value: list[NotApplicable]) -> list[NotApplicable]:
        names = [place_name(mark.topic, mark.section) for mark in value]
        refuse_twice("marked", names)
        # A mark on a topic covers its sections, so a second mark under it would be a second reason for one place.
        marked = {mark.topic for mark in value if mark.section is None}
        covered = [name for mark, name in zip(value, names) if mark.section is not None and mark.topic in marked]
        if covered:
            msg = f"the mark on its topic already covers {', '.join(covered)}"
            raise ValueError(msg)
        return value

    def stored(self) -> dict[str, object]:
        return self.model_dump(mode="json", exclude_none=True)
