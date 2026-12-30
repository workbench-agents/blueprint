from blueprint.links import linking
from blueprint.links.model import NewLinks
from blueprint.record import store as records
from blueprint.record.loaded import Records
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.stdin import read_model
from blueprint.unit.schema import SCHEMA
from blueprint.unit.store import chosen_unit

LINK = Usage(
    "blueprint unit link <short_name> --unit <number>, with its anchors and proofs as JSON on standard input",
    positional="short_name",
    singles=frozenset({"unit"}),
)


def link(args: list[str]) -> dict[str, object]:
    parsed = parse(args, LINK)
    short_name = parsed.positional
    records.check_short_name(short_name)
    number = chosen_unit(parsed.singles.get("unit"), LINK)
    new = read_model(NewLinks, SCHEMA.text, "The unit was not linked.", where=", as link_schema")
    root = repo.repo_root()
    found = Records(root).find(short_name)
    folder = found.folder
    with repo.locked(folder):
        _ = found.record  # refused when the record cannot be used
        links_now = linking.prepared(found, number, new)
        written_now = linking.write(folder, number, links_now)
    return {
        "unit": number,
        "links": links_now.stored(),
        "folder": str(folder),
        "written": written_now,
        # A unit with no proof is linked, and counted as a gap (links:D014).
        "gaps": [] if new.proofs else ["no_proof"],
    }
