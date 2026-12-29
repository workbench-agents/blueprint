from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from blueprint.repo import pin
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors

TABLE = f"{pin.SECTION}.{pin.COVERAGE}"
# As git takes it: a file, a folder, or a pattern such as *_test.go.
GitPath = Annotated[str, Field(min_length=1)]


class Settings(BaseModel):
    # Which files count, as the repository says it: Blueprint cannot tell code from the rest in every language.
    model_config = ConfigDict(extra="forbid")

    code: Annotated[list[GitPath], Field(min_length=1)]
    tests: list[GitPath] = []
    leave_out: list[GitPath] = []


def named(path: Path) -> bool:
    return (pin.section(path) or {}).get(pin.COVERAGE) is not None


def read(path: Path) -> Settings:
    found = (pin.section(path) or {}).get(pin.COVERAGE)
    if found is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"{path} does not say which files are the repository's code, so there is nothing to count.",
            f"With no section [{pin.SECTION}] in that file, run `blueprint repo setup` first: the table without a pin "
            "would stop every command. Then find the folders of the code and of its tests, and once the user agrees "
            f'with them, add the table [{TABLE}] that names them, as in code = ["src"] and tests = ["tests"]. An entry '
            "is a file, a folder or a git pattern such as *_test.go; leave_out, in the same form, takes files out, "
            "such as a lock file.",
        )
    try:
        return Settings.model_validate(found)
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"[{TABLE}] in {path} cannot be used: {field_errors(error)}.",
            "Correct it: it holds code and, when wanted, tests and leave_out, each a list of files, folders or git "
            "patterns.",
        ) from None
