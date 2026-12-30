import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from blueprint.shared.reply import field_errors


@dataclass(frozen=True)
class Faulty:
    problems: str
    content: object


def as_far_as_read(data: bytes) -> object:
    # What a damaged file holds, so the agent can correct it: its JSON, or its text when it is none.
    try:
        return json.loads(data)
    except ValueError:
        return data.decode(errors="replace")


def read[M: BaseModel](model: type[M], path: Path) -> M | Faulty:
    data = path.read_bytes()
    try:
        # Strict, from the text, as for record.json: a file is held to the model exactly.
        return model.model_validate_json(data, strict=True)
    except ValidationError as error:
        return Faulty(field_errors(error), as_far_as_read(data))
