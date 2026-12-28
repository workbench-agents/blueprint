from blueprint.outline import store
from blueprint.outline.model import Outline, place_name
from blueprint.outline.places import applied, problems, required_places
from blueprint.record import store as records
from blueprint.record.faults import answered
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, Partial, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.topics.model import Topic, TypeName
from blueprint.tree import store as tree
from blueprint.unit.model import kind_order
from blueprint.unit.store import Faulty, read_units, unit_numbers

SCHEMA = Usage("blueprint outline schema")
REVISE = Usage(
    "blueprint outline revise <short_name>, with the whole outline as JSON on standard input",
    positional="short_name",
)


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": Outline.model_json_schema(),
        "detail": "declared_sections holds only the record's own sections. The sections its types require come from "
        "`blueprint record schema --type <name>`. `blueprint outline revise` replaces the whole file, so send both "
        "lists, the one that did not change as well.",
    }


def held_marks(
    types: list[TypeName], new: Outline, old: Outline | Faulty, placed: dict[str, tuple[str, str | None]]
) -> list[str]:
    # Only what this outline newly marks is held to the units (outline-revise:D003): a unit the old outline's
    # marks already covered stays, and record show lists it as misplaced (#126).
    before = None if isinstance(old, Faulty) else applied(types, old)
    found = []
    for index, mark in enumerate(new.not_applicable):
        # A mark on a topic covers its sections, so a unit anywhere under the topic holds it.
        there = [
            number
            for number, (topic, section) in placed.items()
            if topic == mark.topic
            and mark.section in {None, section}
            and (before is None or before.marked(mark.topic, section) is None)
        ]
        if not there:
            continue
        where = f"{place_name(mark.topic, mark.section)} has units {', '.join(there)}"
        if before is None:
            where += f"; the {store.OUTLINE_FILE} it replaces cannot be read, so the mark may be new"
        found.append(f"not_applicable.{index}: {where}")
    return found


def held_sections(
    types: list[TypeName], new: Outline, old: Outline | Faulty, placed: dict[str, tuple[str, str | None]]
) -> list[str]:
    after = applied(types, new).topics
    # When the outline it replaces cannot be read, any section a unit names may have been declared there.
    before = (
        None
        if isinstance(old, Faulty)
        else {(declared.topic.value, declared.section) for declared in old.declared_sections}
    )
    removed: dict[tuple[str, str], list[str]] = {}
    for number, (topic, section) in placed.items():
        if section is None or topic not in set(Topic) or Topic(topic) not in after:
            continue
        if section in {slot.name for slot in after[Topic(topic)]} or (
            before is not None and (topic, section) not in before
        ):
            continue
        removed.setdefault((topic, section), []).append(number)
    if before is None:
        return [
            f"declared_sections: units {', '.join(numbers)} sit in {topic} / {section}, which this outline does not "
            f"declare; the {store.OUTLINE_FILE} it replaces cannot be read, so it may have declared it"
            for (topic, section), numbers in removed.items()
        ]
    return [
        f"declared_sections: {topic} / {section} is left out, but units {', '.join(numbers)} sit in it"
        for (topic, section), numbers in removed.items()
    ]


def revise(args: list[str]) -> dict[str, object] | Partial:
    short_name = parse(args, REVISE).positional
    records.check_short_name(short_name)
    outline = read_model(Outline, SCHEMA.text, "The outline was not revised.")
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        # Under the lock that unit writes take, so no unit is placed where this outline is being changed.
        with repo.locked(folder):
            record = records.load(folder)
            found = problems(record.types, outline)
            if found:
                raise RefusalError(
                    ErrorCode.INVALID_INPUT,
                    f"The outline was not revised. {'; '.join(found)}.",
                    f"The record's types ({', '.join(record.types)}) require: "
                    f"{required_places(record.types).listed()}. A section is declared under one of these topics; "
                    "a mark is put on one of these topics or sections.",
                )
            units = read_units(folder, unit_numbers(folder))
            placed = dict(sorted(units.places().items(), key=lambda item: kind_order(item[0])))
            old = store.read_outline(folder, record.types)
            held = held_marks(record.types, outline, old, placed) + held_sections(record.types, outline, old, placed)
            if held:
                raise RefusalError(
                    ErrorCode.CONFLICT,
                    f"The outline was not revised. {'; '.join(held)}.",
                    f"A place that holds units can be neither newly marked nor removed. Move each unit named "
                    f"first with `blueprint unit revise {short_name} --unit <number>`, or send the outline without "
                    "that mark and with that section.",
                )
            store.write_outline(folder, outline)
    # The outline just written is sound, whatever its file held before.
    fields: dict[str, object] = {"outline": outline.stored(), "folder": str(folder)}
    return answered(fields, short_name, units, outline, wrote=f"{store.OUTLINE_FILE} was revised.")


COMMANDS = [
    Command("outline", "schema", "Return the schema of the JSON that `outline revise` takes.", schema),
    Command(
        "outline",
        "revise",
        "Replace a record's outline (its declared sections and its not-applicable marks) with JSON on standard input.",
        revise,
    ),
]
