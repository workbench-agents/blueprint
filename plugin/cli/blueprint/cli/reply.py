import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum

from pydantic import ValidationError


class Status(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"


class ErrorCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    UNKNOWN_COMMAND = "unknown_command"
    NOT_ALLOWED_NOW = "not_allowed_now"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    ENVIRONMENT = "environment"
    INTERNAL = "internal"


@dataclass(frozen=True)
class NextAction:
    command: str
    about: str


class RefusalError(Exception):
    def __init__(self, code: ErrorCode, message: str, hint: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


# "ok" was the envelope's first name; it stays reserved so that no command brings it back as a field.
ENVELOPE_KEYS = frozenset({"status", "ok", "error", "message", "hint", "next"})
# The fields that say why a reply is partial: a partial reply has one of them, and an ok reply has none.
CAUSE_KEYS = frozenset({"faulty", "faulty_outline", "faulty_links"})


def check_fields(fields: dict[str, object]) -> None:
    clash = sorted(ENVELOPE_KEYS & fields.keys())
    if clash:
        msg = f"a command's fields use envelope names: {clash}"
        raise ValueError(msg)


@dataclass(frozen=True)
class Ok:
    fields: dict[str, object]
    next: list[NextAction]

    def __post_init__(self) -> None:
        check_fields(self.fields)
        cause = sorted(CAUSE_KEYS & self.fields.keys())
        if cause:
            msg = f"a reply that names a faulty file is partial, not ok: {cause}"
            raise ValueError(msg)


@dataclass(frozen=True)
class Partial:
    # What a command returns, in place of its fields, when a file it used is still faulty.
    fields: dict[str, object]
    hint: str
    next: list[NextAction] = field(default_factory=list)

    def __post_init__(self) -> None:
        check_fields(self.fields)
        if not any(self.fields.get(key) for key in CAUSE_KEYS) or not self.hint:
            msg = "a partial reply names a faulty file and has a hint"
            raise ValueError(msg)


@dataclass(frozen=True)
class Failure:
    error: ErrorCode
    message: str
    hint: str
    next: list[NextAction]


type Reply = Ok | Partial | Failure


def to_json(reply: Reply) -> str:
    next_actions = [asdict(action) for action in reply.next]
    match reply:
        case Ok():
            body = {"status": Status.OK, **reply.fields, "next": next_actions}
        case Partial():
            body = {"status": Status.PARTIAL, **reply.fields, "hint": reply.hint, "next": next_actions}
        case Failure():
            body = {
                "status": Status.FAILED,
                "error": reply.error,
                "message": reply.message,
                "hint": reply.hint,
                "next": next_actions,
            }
    # Python writes NaN and Infinity, which are not JSON; refused here, they never reach a reply.
    return json.dumps(body, allow_nan=False)


def field_errors(error: ValidationError, *, unknown_field: str | None = None) -> str:
    # unknown_field is what to say of a field the model does not have, in place of pydantic's words.
    lines = []
    for item in error.errors():
        *parents, last = item["loc"] or ("input",)
        unknown = item["type"] == "extra_forbidden"
        if last == "[key]" and not unknown:  # pydantic's mark of a key the field may not hold, not of its value
            last, unknown = parents.pop(), True
        where = ".".join(str(part) or '""' for part in [*parents, last])
        count = f" (it has {len(item['input'])})" if item["type"] in {"string_too_long", "string_too_short"} else ""
        problem = unknown_field if unknown_field and unknown else item["msg"]
        lines.append(f"{where}: {problem}{count}")
    return "; ".join(lines)
