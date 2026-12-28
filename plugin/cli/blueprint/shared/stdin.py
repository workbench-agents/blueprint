import json
import sys

from pydantic import BaseModel, ValidationError

from blueprint.shared.reply import ErrorCode, RefusalError, field_errors


def read_input(schema_command: str) -> object:
    # A terminal would wait for typing that never comes; a closed standard input is None.
    try:
        text = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    except UnicodeDecodeError:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            "Standard input is not UTF-8 text.",
            f"Send one JSON object as UTF-8. `{schema_command}` returns its schema.",
        ) from None
    if not text.strip():
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            "Nothing was sent on standard input.",
            f"Send the JSON on standard input. `{schema_command}` returns its schema.",
        )
    try:
        return json.loads(text)
    except (ValueError, RecursionError):  # RecursionError: nested too deeply to read
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            "Standard input is not valid JSON.",
            f"Send one JSON object. `{schema_command}` returns its schema.",
        ) from None


def read_model[T: BaseModel](model: type[T], schema_command: str, refused: str, where: str = "") -> T:
    # refused says what was not done, such as "The unit was not created."; where, in what field of the reply of
    # schema_command the model's schema is, when it is not in `schema`.
    try:
        return model.model_validate(read_input(schema_command))
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{refused} {field_errors(error)}",
            f"Fix every field named and send it again. `{schema_command}` returns the schema{where}.",
        ) from None
