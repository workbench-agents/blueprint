from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from blueprint.shared.described import DescribedEnum

# More would not be tried in the time of one call anyway.
BREAKS_LIMIT = 50


CAUGHT_ABOUT = (
    "The tests fail, or run out of time, with the break and pass without it. Read in the output that an assertion "
    "failed: code that no longer loads fails every test and tells nothing."
)
FAILS_ANYWAY_ABOUT = (
    "The tests fail with the break and without it, so they tell nothing here: a name is wrong, or one needs something "
    "the copy does not have. output is that of the run with the break, output_without that of the one without it."
)


class Result(DescribedEnum):
    CAUGHT = "caught", CAUGHT_ABOUT
    MISSED = "missed", "The tests pass with the break. Read in the output that they ran and were not skipped."
    FAILS_ANYWAY = "fails_anyway", FAILS_ANYWAY_ABOUT
    NOT_TRIED = "not_tried", "The time of the call was over. Send it again."


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str = Field(min_length=1, description="The file, by its path from the repository's root.")
    old: str = Field(min_length=1, description="The text to replace, which stands once in the file.")
    new: str = Field(description="The text in its place; empty to leave the old one out.")

    @model_validator(mode="after")
    def changes_something(self) -> "Edit":
        if self.old == self.new:
            msg = "old and new are the same"
            raise ValueError(msg)
        return self


class Break(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, description="What the reply calls the break, such as D003-no-lock.")
    edits: list[Edit] = Field(min_length=1, description="The change, made as one.")
    tests: list[Annotated[str, Field(pattern=r"^[^\x00]+$")]] = Field(
        min_length=1,
        description="The tests that should catch it, each as the repository's test command takes it, such as "
        "tests/test_login.py::test_lock. Name a file or a folder to look for one that is not linked.",
    )


class Breaks(BaseModel):
    # What `verify try` takes.
    model_config = ConfigDict(extra="forbid")

    breaks: list[Break] = Field(min_length=1, max_length=BREAKS_LIMIT)

    @model_validator(mode="after")
    def each_name_once(self) -> "Breaks":
        names = [one.name for one in self.breaks]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            msg = f"two breaks have the name {', '.join(twice)}"
            raise ValueError(msg)
        return self
