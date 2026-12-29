from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    noun: str
    verb: str
    about: str
    run: Callable[[list[str]], dict[str, object]]

    @property
    def spelling(self) -> str:
        return f"blueprint {self.noun} {self.verb}"
