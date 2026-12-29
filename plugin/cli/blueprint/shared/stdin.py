import json
import sys
from pathlib import Path

from pydantic import BaseModel, ValidationError

from blueprint.shared.reply import ErrorCode, RefusalError, field_errors


def read_text(file: str | None) -> str:
    if file is not None:
        try:
            return Path(file).read_text(encoding="utf-8")
        except OSError as error:
            raise RefusalError(
                ErrorCode.INVALID_INPUT,
                f"--from {file} cannot be read: {error.strerror}.",
                "Name a file that is there.",
            ) from None
    # A terminal would wait for typing that never comes; a closed standard input is None.
    return "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()


def read_input(schema_command: str, file: str | None = None) -> object:
    source = "Standard input" if file is None else file
    try:
        text = read_text(file)
    except UnicodeDecodeError:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{source} is not UTF-8 text.",
            f"Send one JSON object as UTF-8. `{schema_command}` returns its schema.",
        ) from None
    if not text.strip():
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            "Nothing was sent on standard input." if file is None else f"{file} is empty.",
            f"Send the JSON {'on standard input' if file is None else 'in it'}. `{schema_command}` returns its schema.",
        )
    try:
        return json.loads(text)
    except (ValueError, RecursionError):  # RecursionError: nested too deeply to read
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{source} is not valid JSON.",
            f"Send one JSON object. `{schema_command}` returns its schema.",
        ) from None


def read_model[T: BaseModel](
    model: type[T], schema_command: str, refused: str, where: str = "", file: str | None = None
) -> T:
    # refused says what was not done, such as "The unit was not created."; where, in what field of the reply of
    # schema_command the model's schema is, when it is not in `schema`; file, what --from names in place of standard
    # input.
    try:
        return model.model_validate(read_input(schema_command, file))
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{refused} {field_errors(error)}",
            f"Fix every field named and send it again. `{schema_command}` returns the schema{where}.",
        ) from None
