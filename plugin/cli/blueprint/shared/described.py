from enum import StrEnum
from typing import Self


class DescribedEnum(StrEnum):
    about: str

    def __new__(cls, value: str, about: str) -> Self:
        member = str.__new__(cls, value)
        member._value_ = value
        member.about = about
        return member

    @classmethod
    def table(cls) -> dict[str, str]:
        return {member.value: member.about for member in cls}

    @classmethod
    def described(cls) -> str:
        return " ".join(f"{member.value}: {member.about}" for member in cls)
