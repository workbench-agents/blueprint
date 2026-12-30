from pathlib import Path

from blueprint.links import linking
from blueprint.links.model import LinksFile
from blueprint.record import store as records
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree

# What the commands that take the judgement of many units in one call share. refused says what was not done, such as
# "Nothing was linked."


def together(refused: str, found: list[RefusalError]) -> RefusalError:
    # Every fault of every unit is told at once, and then nothing is written.
    codes = {refusal.code for refusal in found}
    return RefusalError(
        codes.pop() if len(codes) == 1 else ErrorCode.INVALID_INPUT,
        f"{refused} {' '.join(refusal.message for refusal in found)}",
        " ".join(dict.fromkeys(refusal.hint for refusal in found)),
    )


def folders_of(root: Path, short_names: set[str], refused: str) -> dict[str, Path]:
    folders: dict[str, Path] = {}
    faults = []
    for short_name in sorted(short_names):
        try:
            folders[short_name] = tree.find(root, short_name)
            records.load(folders[short_name])  # refused when the record cannot be used
        except RefusalError as refusal:
            faults.append(refusal)
    if faults:
        raise together(refused, faults)
    return folders


def write(units: list[tuple[Path, str, LinksFile]]) -> dict[str, bool]:
    # Whether each unit's links file was written. A write that fails names the ones before it: a repeat is safe.
    written: dict[str, bool] = {}
    for folder, number, new in units:
        name = f"{folder.name}:{number}"
        try:
            written[name] = linking.write(folder, number, new)
        except OSError as error:
            raise RefusalError(
                ErrorCode.ENVIRONMENT,
                f"{name} could not be written: {error}. Written before it: {', '.join(written) or 'none'}.",
                "Make the file writable, then send the same judgement again: a unit written already is left as it is.",
            ) from error
    return written
