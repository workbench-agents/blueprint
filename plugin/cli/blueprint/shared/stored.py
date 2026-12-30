import json
import math
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from blueprint.shared.reply import field_errors


@dataclass(frozen=True)
class Faulty:
    problems: str
    content: object


def not_json(constant: str) -> object:
    raise ValueError(constant)


def finite(number: str) -> float:
    value = float(number)
    if not math.isfinite(value):
        raise ValueError(number)
    return value


def as_far_as_read(data: bytes) -> object:
    # What a damaged file holds, so the agent can correct it: its JSON, or its text when a reply cannot hold it.
    try:
        # NaN and Infinity are not JSON, and a number as large as 1e999 reads as infinity;
        # passed on, either would turn the reply into an internal error.
        return json.loads(data, parse_constant=not_json, parse_float=finite)
    except (ValueError, RecursionError):
        return data.decode(errors="replace")


def read[M: BaseModel](model: type[M], path: Path) -> M | Faulty:
    data = path.read_bytes()
    try:
        # Strict, from the text, as for record.json: a file is held to the model exactly.
        return model.model_validate_json(data, strict=True)
    except ValidationError as error:
        return Faulty(field_errors(error), as_far_as_read(data))
