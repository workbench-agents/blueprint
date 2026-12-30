import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from blueprint.record.loaded import Loaded, Records
from blueprint.record.model import SHORT_NAME_PATTERN
from blueprint.shared.stored import Faulty
from blueprint.tree import store as tree
from blueprint.unit.model import NUMBER_PATTERN
from blueprint.unit.store import unit_file, unit_numbers

# A unit cites another with a wikilink in its prose: [[D003]] in its own record, [[auth:D003]] from another.
LINK = re.compile(r"\[\[([^\[\]]*)\]\]")
TARGET = re.compile(rf"(?:({SHORT_NAME_PATTERN.strip('^$')}):)?({NUMBER_PATTERN})")
# The fields that may hold one; a title is said in lists, where a link would only be noise.
LINKED_FIELDS = ("statement", "why")
# Text in backticks is code, as in Markdown, where a link is shown and not followed: `[[auth:D003]]` is an example.
CODE = re.compile(r"`[^`]*`")
SHAPE = "[[D003]] for a unit of this record, [[auth:D003]] for a unit of another"


def cited(text: str, short_name: str) -> set[str]:
    # Every unit a text links to, as short:number, whether or not it exists; malformed links are left out.
    found = set()
    for inner in LINK.findall(CODE.sub("", text)):
        target = TARGET.fullmatch(inner)
        if target is not None:
            found.add(f"{target[1] or short_name}:{target[2]}")
    return found


def in_file(path: Path, short_name: str) -> set[str]:
    # A unit file is read field by field, as the write check reads it, so a backtick in one field never pairs with
    # one in another. A file that is not a JSON object is read as text, so a broken file still holds its links.
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        content = json.loads(text)
    except (ValueError, RecursionError):
        return cited(text, short_name)
    if not isinstance(content, dict):
        return cited(text, short_name)
    return {target for value in content.values() if isinstance(value, str) for target in cited(value, short_name)}


def by_unit(record: Loaded, number: str) -> set[str]:
    # Every unit a unit cites. A damaged one is read again, as text when it holds nothing better.
    unit = record.unit(number)
    if isinstance(unit, Faulty):
        return in_file(unit_file(record.folder, number), record.short_name)
    return {
        target
        for value in unit.stored().values()
        if isinstance(value, str)
        for target in cited(value, record.short_name)
    }


@dataclass
class Lookup:
    # The units a link may name: the record's own as they stand now, and the tree's, read once when first needed.
    root: Path
    short_name: str
    numbers: list[str]
    found: dict[str, list[Path]] | None = field(default=None, init=False)

    def missing(self, short_name: str, number: str) -> str | None:
        if short_name == self.short_name:
            return None if number in self.numbers else f"the record has no unit {number}"
        if self.found is None:
            self.found = tree.records(self.root)
        folders = self.found.get(short_name, [])
        if not folders:
            return f"there is no record named {short_name!r}"
        if len(folders) > 1:
            return f"{len(folders)} records are named {short_name!r}"
        return None if number in unit_numbers(folders[0]) else f"the record {short_name!r} has no unit {number}"


def problems(fields: dict[str, str], number: str | None, lookup: Lookup) -> list[str]:
    # What is wrong with the links of a unit's fields; number is None for a unit not created yet.
    found = []
    title = CODE.sub("", fields["title"])
    if "[[" in title or "]]" in title:
        found.append("title: a title holds no link")
    for name in LINKED_FIELDS:
        text = CODE.sub("", fields[name])
        if "[[" in LINK.sub("", text) or "]]" in LINK.sub("", text):
            found.append(f"{name}: a [[ or ]] opens or closes no link")
        for inner in LINK.findall(text):
            target = TARGET.fullmatch(inner)
            link = f"[[{inner}]]"
            if target is None:
                found.append(f"{name}: {link} names no unit; a link is {SHAPE}")
            elif target[1] == lookup.short_name:
                found.append(f"{name}: {link} names this record; write [[{target[2]}]]")
            elif target[1] is None and target[2] == number:
                found.append(f"{name}: {link} is the unit itself, which cannot cite itself")
            else:
                missing = lookup.missing(target[1] or lookup.short_name, target[2])
                if missing is not None:
                    found.append(f"{name}: {link} names no unit: {missing}")
    return found


def citing(records: Records) -> dict[str, set[str]]:
    # For each unit cited anywhere in the tree, the units that cite it; a damaged file counts too.
    found: dict[str, set[str]] = {}
    for record in records.all():
        for number in record.numbers:
            for target in by_unit(record, number):
                found.setdefault(target, set()).add(f"{record.short_name}:{number}")
    return found


def of_units(record: Loaded, numbers: list[str]) -> dict[str, dict[str, list[str]]]:
    # Both directions for each unit named: what it cites, and what cites it.
    citers = citing(record.records)
    shown = {}
    for number in numbers:
        shown[number] = {
            "cites": sorted(by_unit(record, number)),
            "cited_by": sorted(citers.get(f"{record.short_name}:{number}", set())),
        }
    return shown


RENAME = (
    "Tell the user that a short name is unique in the repository: all but one of those records have to be renamed "
    "by hand."
)


def wordings(record: Loaded, number: str) -> tuple[dict[str, str], list[tuple[str, str]]]:
    # The wording of each unit the unit cites, as it is now (links:D012), and for each one that cannot be read, what is
    # wrong and the fix that repairs it. Each fix is a command that does not lead back to `unit link`.
    found: dict[str, str] = {}
    wrong: list[tuple[str, str]] = []
    folder = record.folder
    records = tree.records(record.root)
    revise_own = (
        f"Send all the fields of {number}, with the link corrected or removed, to "
        f"`blueprint unit revise {folder.name} --unit {number}`."
    )
    for target in sorted(by_unit(record, number)):
        short_name, _, cited_number = target.partition(":")
        folders = [folder] if short_name == folder.name else records.get(short_name, [])
        if not folders:
            wrong.append((f"{target}: there is no record named {short_name!r}", revise_own))
        elif len(folders) > 1:
            wrong.append((f"{target}: {len(folders)} records are named {short_name!r}", RENAME))
        elif not unit_file(folders[0], cited_number).is_file():
            wrong.append((f"{target}: the record {short_name!r} has no unit {cited_number}", revise_own))
        else:
            unit = record.records.at(folders[0]).unit(cited_number)
            if isinstance(unit, Faulty):
                fix = f"Repair {target} first: `blueprint record validate {short_name}` returns what its file holds."
                wrong.append((f"{target}: its file is damaged", fix))
            else:
                found[target] = unit.wording
    return found, wrong
