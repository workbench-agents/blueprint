from blueprint.links.model import NewLinks
from blueprint.shared.args import Usage, parse
from blueprint.unit.model import Kind, NewUnit

SCHEMA = Usage("blueprint unit schema")


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": NewUnit.model_json_schema(),
        "kinds": {kind.value: kind.about for kind in Kind},
        "link_schema": NewLinks.model_json_schema(),
    }
