from pydantic import AfterValidator, StringConstraints
from pydantic_core import PydanticCustomError

# A text a little over its limit still says one thing. Only the limit itself is ever stated.
TOLERANCE_PERCENT = 10
# Spaces at the edges of a text are dropped before it is counted, checked or stored.
TRIMMED = StringConstraints(strip_whitespace=True, min_length=1)


def within(limit: int) -> AfterValidator:
    def check(value: str) -> str:
        if len(value) > limit + limit * TOLERANCE_PERCENT // 100:
            # Pydantic's own max_length error, so the reply states the limit and the count the same way.
            raise PydanticCustomError(
                "string_too_long", "String should have at most {max_length} characters", {"max_length": limit}
            )
        if not value.strip() or not value.isprintable():
            msg = "the text has to be visible text on one line"
            raise ValueError(msg)
        return value

    return AfterValidator(check)
