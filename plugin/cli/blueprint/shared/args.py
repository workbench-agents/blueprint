from dataclasses import dataclass

from blueprint.shared.reply import ErrorCode, RefusalError


@dataclass(frozen=True)
class Usage:
    text: str
    positional: str = ""
    # The positional may be left out; the command then acts on everything it could have named.
    positional_optional: bool = False
    lists: frozenset[str] = frozenset()
    singles: frozenset[str] = frozenset()
    # A switch takes no value: given or not.
    switches: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Parsed:
    positional: str
    lists: dict[str, list[str]]
    singles: dict[str, str]
    switches: frozenset[str] = frozenset()


class UsageAskedError(Exception):
    """A command was given --help alone; its usage is the answer, and the command does nothing."""


def refusal(usage: Usage, message: str) -> RefusalError:
    return RefusalError(ErrorCode.INVALID_INPUT, message, f"Run it as: {usage.text}")


def parse(args: list[str], usage: Usage) -> Parsed:
    if args == ["--help"]:
        raise UsageAskedError(usage.text)
    positional: str | None = None
    lists: dict[str, list[str]] = {name: [] for name in usage.lists}
    singles: dict[str, str] = {}
    switches: set[str] = set()
    rest = iter(args)
    for arg in rest:
        if arg.startswith("-"):
            name = arg.removeprefix("--")
            known = name in lists or name in usage.singles or name in usage.switches
            if not arg.startswith("--") or not known:
                raise refusal(usage, f"{arg!r} is not a flag of this command.")
            if name in usage.switches:
                if name in switches:
                    raise refusal(usage, f"{arg} is given twice; it is a switch, given once or left out.")
                switches.add(name)
                continue
            value = next(rest, None)
            if value is None or value.startswith("-"):
                raise refusal(usage, f"{arg} needs a value after it.")
            if name in lists:
                lists[name].append(value)
            elif name in singles:
                raise refusal(usage, f"{arg} is given twice; it takes one value.")
            else:
                singles[name] = value
        elif positional is not None or not usage.positional:
            raise refusal(usage, f"Unexpected argument {arg!r}.")
        elif not arg and usage.positional_optional:
            # Left out and given empty would otherwise read the same, and they are not the same request.
            raise refusal(usage, f"<{usage.positional}> is empty; name one or leave it out.")
        else:
            positional = arg
    if usage.positional and positional is None and not usage.positional_optional:
        raise refusal(usage, f"<{usage.positional}> is missing.")
    return Parsed(positional or "", lists, singles, frozenset(switches))
