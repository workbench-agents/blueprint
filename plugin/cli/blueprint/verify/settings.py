from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from blueprint.repo import pin
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors

TABLE = f"{pin.SECTION}.{pin.VERIFY}"
ShellCommand = Annotated[str, Field(min_length=1)]


class Settings(BaseModel):
    # How the tests run, as the repository says it: Blueprint cannot tell in every language.
    model_config = ConfigDict(extra="forbid")

    test: ShellCommand
    setup: ShellCommand | None = None


def read(path: Path) -> Settings:
    found = (pin.section(path) or {}).get(pin.VERIFY)
    if found is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"{path} does not say how the repository's tests run, so no break can be tried.",
            "Follow the tests by reading, as the guide says, and tell the user what would let breaks run: the table "
            f'[{TABLE}] in that file, with test, the command that runs the tests named after it, such as "uv run '
            'pytest -q", and, when a fresh clone needs it, setup, the command that installs what the tests use, such '
            'as "uv sync". Add it only once they agree.',
        )
    try:
        return Settings.model_validate(found)
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.ENVIRONMENT,
            f"[{TABLE}] in {path} cannot be used: {field_errors(error)}.",
            "Tell the user: it holds test and, when wanted, setup, each a shell command.",
        ) from None
