from collections.abc import Generator, Sequence
from contextlib import ExitStack, contextmanager
from pathlib import Path

from blueprint.links import linking
from blueprint.links.model import LinksFile, OfUnit
from blueprint.links.report import Report, report_of
from blueprint.record.loaded import Loaded, Records
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError

# What the commands that take the judgement of many units in one call share. refused says what was not done, such as
# "Nothing was linked."


def together(refused: str, found: list[RefusalError]) -> RefusalError:
    # Every fault of every unit is told at once, and then nothing is written. A conflict keeps its code among others,
    # as only the user can settle it.
    codes = {refusal.code for refusal in found}
    mixed = ErrorCode.CONFLICT if ErrorCode.CONFLICT in codes else ErrorCode.INVALID_INPUT
    return RefusalError(
        codes.pop() if len(codes) == 1 else mixed,
        f"{refused} {' '.join(refusal.message for refusal in found)}",
        " ".join(dict.fromkeys(refusal.hint for refusal in found)),
    )


@contextmanager
def judging(root: Path, judged: Sequence[OfUnit], refused: str) -> Generator[Report]:
    # The records of the units judged are locked, and where every unit stands is worked out under the locks, so what is
    # judged and written is what was read.
    records = Records(root)
    found: dict[str, Loaded] = {}
    faults: dict[str, RefusalError] = {}
    with ExitStack() as locks:
        for short_name in sorted({one.record for one in judged}):
            try:
                found[short_name] = records.find(short_name)
            except RefusalError as refusal:
                faults[short_name] = refusal
        for record in found.values():
            locks.enter_context(repo.locked(record.folder))
        for short_name, record in found.items():
            try:
                _ = record.record  # refused when the record cannot be used
            except RefusalError as refusal:
                faults[short_name] = refusal
        if faults:
            raise together(refused, [faults[short_name] for short_name in sorted(faults)])
        yield report_of(records)


def write(found: Report, new: dict[str, LinksFile]) -> dict[str, bool]:
    # Whether each unit's links file was written. A write that fails names the ones before it: a repeat is safe.
    written: dict[str, bool] = {}
    for name, links in new.items():
        short_name, _, number = name.partition(":")
        try:
            written[name] = linking.write(found.records[short_name].folder, number, links)
        except OSError as error:
            raise RefusalError(
                ErrorCode.ENVIRONMENT,
                f"{name} could not be written: {error}. Written before it: {', '.join(written) or 'none'}.",
                "Make the file writable, then send the same judgement again: a unit written already is left as it is.",
            ) from error
    return written
