import json

import pytest

from blueprint.record.state import RecordState, UnitState, combined, computed, unit_states
from tests.plugin.cli.blueprint.links.support import LINK, linked_repo
from tests.plugin.cli.blueprint.support import (
    COUNTERS,
    SYSTEM,
    UNIT,
    links_file,
    record_file,
    refused_as_damaged,
    write_links,
)

UNDER = ("record", "create", "--under")


def record(cli, under: str, short_name: str, types: list[str]) -> None:
    code, reply = cli(*UNDER, under, stdin={"name": short_name, "short_name": short_name, "types": types})
    assert code == 0, reply


def units(cli, short_name: str, *kinds: str) -> None:
    for number, kind in enumerate(kinds):
        code, reply = cli("unit", "create", short_name, "--kind", kind, stdin=UNIT | {"title": f"{kind} {number}"})
        assert code == 0, reply


def states(cli, short_name: str) -> tuple[str, dict[str, int]]:
    code, reply = cli("record", "show", short_name)
    assert code == 0, reply
    return reply["record"]["state"], reply["record"]["unit_states"]


def planned(count: int) -> dict[str, int]:
    return {"planned": count, "implemented": 0, "verified": 0}


@pytest.fixture
def tree(repo, cli) -> None:
    # blueprint (system) holds auth (code) and lifecycle (system), which holds cli (code).
    cli("tree", "init", stdin=SYSTEM)
    record(cli, "blueprint", "auth", ["code"])
    record(cli, "blueprint", "lifecycle", ["system"])
    record(cli, "lifecycle", "cli", ["code"])


def test_a_component_counts_its_decisions_and_constraints_and_no_rejected_approach(tree, cli):
    units(cli, "auth", "D", "D", "C", "R")
    assert states(cli, "auth") == ("planned", planned(3))


def test_a_system_counts_the_components_beneath_it_at_any_depth_and_none_of_its_systems_units(tree, cli):
    units(cli, "blueprint", "D", "C")
    units(cli, "lifecycle", "D")
    units(cli, "auth", "D", "C")
    units(cli, "cli", "D", "D", "R")
    assert states(cli, "blueprint") == ("planned", planned(4))
    assert states(cli, "lifecycle") == ("planned", planned(2))


def test_a_systems_state_says_that_it_is_of_the_components_beneath_it(tree, cli):
    _, system = cli("record", "show", "lifecycle")
    assert "The components beneath it. Its own units are not counted" in system["record"]["state_of"]
    assert "state_of" not in cli("record", "show", "auth")[1]["record"]


def test_a_system_with_nothing_beneath_it_is_planned(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    assert states(cli, "blueprint") == ("planned", planned(0))


def test_a_system_has_no_state_while_the_file_of_a_record_beneath_it_cannot_be_used(tree, repo, cli):
    # It may be a system, whose own units do not count.
    units(cli, "blueprint", "D")
    (repo / "blueprint" / "blueprint" / "lifecycle" / "record.json").write_text("{")
    code, reply = cli("record", "show", "blueprint")
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    assert "lifecycle/record.json" in reply["message"]
    assert cli("record", "show", "blueprint", "--unit", "D001")[0] == 0
    code, reply = cli("record", "validate", "blueprint")
    assert (code, reply["issues"]) == (0, [])


def test_a_system_has_a_state_while_a_counter_of_a_component_is_too_low(tree, repo, cli):
    units(cli, "auth", "D")
    file = record_file(repo, "blueprint/auth")
    file.write_text(json.dumps(json.loads(file.read_text()) | {"next_number": COUNTERS}))
    assert states(cli, "blueprint") == ("planned", planned(1))


def test_a_damaged_links_file_of_any_component_leaves_a_system_with_no_state(tree, repo, cli):
    units(cli, "auth", "D")
    units(cli, "cli", "D")
    write_links(repo, "D001", "{", "blueprint/auth")
    write_links(repo, "D001", "{", "blueprint/lifecycle/cli")
    refused_as_damaged(
        cli("record", "show", "blueprint"),
        "blueprint/blueprint/auth/.links/D001.links.json",
        "blueprint/blueprint/lifecycle/cli/.links/D001.links.json",
    )


def test_a_damaged_links_file_of_a_system_beneath_does_not_stop_a_system_as_its_state_needs_none(tree, repo, cli):
    units(cli, "lifecycle", "D")
    write_links(repo, "D001", "{", "blueprint/lifecycle")
    assert states(cli, "blueprint") == ("planned", planned(0))


@pytest.mark.parametrize(
    ("planned_units", "implemented", "verified", "expected"),
    [
        (0, 0, 0, RecordState.PLANNED),
        (3, 0, 0, RecordState.PLANNED),
        (2, 1, 0, RecordState.PARTLY_BUILT),
        (2, 0, 1, RecordState.PARTLY_BUILT),
        (0, 1, 2, RecordState.PARTLY_BUILT),
        (0, 0, 3, RecordState.BUILT),
    ],
)
def test_the_state_follows_the_counts(planned_units, implemented, verified, expected):
    # The rule on its own: `verify judge` is what marks a unit verified.
    counts = {UnitState.PLANNED: planned_units, UnitState.IMPLEMENTED: implemented, UnitState.VERIFIED: verified}
    assert computed(counts) is expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ([], RecordState.PLANNED),
        ([RecordState.PLANNED, RecordState.PLANNED], RecordState.PLANNED),
        ([RecordState.BUILT, RecordState.BUILT], RecordState.BUILT),
        ([RecordState.BUILT, RecordState.PLANNED], RecordState.PARTLY_BUILT),
        ([RecordState.PARTLY_BUILT], RecordState.PARTLY_BUILT),
    ],
)
def test_a_system_is_built_only_when_every_record_beneath_it_is(states, expected):
    assert combined(states) is expected


def test_a_verified_component_beside_an_empty_one_leaves_its_system_partly_built(tree, cli, monkeypatch):
    units(cli, "auth", "D", "C")

    def verified_in_auth(record):
        return [UnitState.VERIFIED if record.short_name == "auth" else state for state in unit_states(record)]

    monkeypatch.setattr("blueprint.record.state.unit_states", verified_in_auth)
    assert states(cli, "auth") == ("built", {"planned": 0, "implemented": 0, "verified": 2})
    assert states(cli, "blueprint") == ("partly_built", {"planned": 0, "implemented": 0, "verified": 2})


def test_show_with_unit_leaves_the_state_out(tree, repo, cli):
    units(cli, "blueprint", "D")
    (repo / "blueprint" / "blueprint" / "auth" / "record.json").chmod(0)
    code, reply = cli("record", "show", "blueprint", "--unit", "D001")
    assert (code, reply["status"]) == (0, "ok")
    assert "state" not in reply["record"]


def test_the_text_heading_spells_the_state_out():
    assert RecordState.PARTLY_BUILT.heading == "partly built"


def test_a_unit_takes_its_state_from_its_links_file(tree, repo, cli):
    units(cli, "auth", "D", "C")
    path = repo / "blueprint" / "blueprint" / "auth" / ".links" / "D001.links.json"
    path.parent.mkdir()
    anchor = {"file": "a.py", "lines": 2, "fingerprint": "0123-0123456789abcdef"}
    path.write_text(
        json.dumps({"state": "implemented", "wording": "0" * 16, "anchors": [anchor], "proofs": [], "references": {}})
    )
    assert states(cli, "auth") == ("partly_built", {"planned": 1, "implemented": 1, "verified": 0})
    # A damaged links file leaves the state unknown, also that of the system above.
    path.write_text("{")
    for record in ("auth", "blueprint"):
        refused_as_damaged(cli("record", "show", record), "blueprint/blueprint/auth/.links/D001.links.json")


def test_a_verified_unit_is_counted_apart_from_an_implemented_one(repo, cli):
    linked_repo(repo, cli)
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    path = links_file(repo, "D001")
    path.write_text(json.dumps(json.loads(path.read_text()) | {"state": "verified"}))
    assert states(cli, "auth") == ("partly_built", {"planned": 0, "implemented": 1, "verified": 1})
