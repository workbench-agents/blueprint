from pathlib import Path

import pytest

from blueprint.record import store
from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, add_unit, edit_record, record_file


UNDER = ("record", "create", "--under", "blueprint")
CLI_RECORD = {"name": "The CLI", "short_name": "cli", "types": ["code"]}


def test_creating_the_same_record_twice_is_a_conflict(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    path = repo / "blueprint" / "blueprint" / "auth" / "record.json"
    before = path.read_text()
    code, reply = cli(*UNDER, stdin=AUTH | {"name": "Another"})
    assert code == 1
    assert reply["error"] == "conflict"
    assert "record show auth" in reply["hint"]
    assert path.read_text() == before


def test_a_record_is_created_in_the_folder_of_the_record_it_goes_under(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin={"name": "The lifecycle", "short_name": "lifecycle", "types": ["system"]})
    code, reply = cli("record", "create", "--under", "lifecycle", stdin=CLI_RECORD)
    assert code == 0, reply
    folder = repo / "blueprint" / "blueprint" / "lifecycle" / "cli"
    assert reply["folder"] == str(folder)
    assert (folder / "record.json").is_file()
    assert set(reply["record"]) == {"name", "short_name", "types", "schema_version", "next_number"}


def test_under_is_required_and_its_hint_names_tree_init_when_there_is_no_tree(repo, cli):
    code, reply = cli("record", "create", stdin="not even JSON")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "--under is missing" in reply["message"]
    assert "blueprint tree init" in reply["hint"]
    assert not (repo / "blueprint").exists()

    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "tree init" not in reply["hint"]
    assert "Records here: blueprint." in reply["hint"]
    assert not (repo / "blueprint" / "blueprint" / "cli").exists()


def test_under_has_to_name_a_record(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", "--under", "billing", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "not_found"
    assert "billing" in reply["message"]
    assert "record create --under <short_name>" in reply["hint"]
    assert not any((repo / "blueprint").rglob("cli"))


def test_under_has_to_be_a_short_name(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", "--under", "blueprint/x", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert not any((repo / "blueprint").rglob("cli"))


@pytest.mark.parametrize(("text", "error"), [("{", "invalid_input"), ('{"schema_version": 2}', "environment")])
def test_a_record_under_one_whose_file_cannot_be_used_is_not_created(repo, cli, text, error):
    cli("tree", "init", stdin=SYSTEM)
    record_file(repo, "blueprint").write_text(text)
    code, reply = cli(*UNDER, stdin=CLI_RECORD)
    assert (code, reply["error"]) == (1, error)
    assert not (repo / "blueprint" / "blueprint" / "cli").exists()


def test_under_has_to_name_a_system(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    code, reply = cli("record", "create", "--under", "auth", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "--under: 'auth' is not a record with the type system" in reply["message"]
    assert not any((repo / "blueprint").rglob("cli"))


def test_a_missing_record_is_not_found_and_the_hint_lists_the_ones_there(repo, cli):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("record", "show", "billing")
    assert code == 1
    assert reply["error"] == "not_found"
    assert "auth" in reply["hint"]


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"status": "planned"}, "status"),
        ({"next_number": {"D": 1, "C": 1}}, "next_number"),
        ({"next_number": {"D": 0, "C": 1, "R": 1}}, "next_number.D"),
        ({"schema_version": "one"}, "schema_version"),
        ({"schema_version": True}, "schema_version"),
        ({"next_number": {"D": True, "C": 1, "R": 1}}, "next_number.D"),
        ({"next_number": {"D": "3", "C": 1, "R": 1}}, "next_number.D"),
        ({"next_number": {"D": 1.5, "C": 1, "R": 1}}, "next_number.D"),
        ({"short_name": "billing"}, "short_name"),
        ({"extra": 1}, "extra"),
        ({"parent": None}, "parent"),
        ({"components": []}, "components"),
        ({"types": ["widget"]}, "types.0"),
    ],
)
def test_a_malformed_record_file_is_refused_with_a_hint_naming_the_field(repo, cli, changes, named):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, **changes)
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert named in reply["hint"]
    assert "blueprint/auth/record.json" in reply["message"]


def test_a_field_a_record_file_may_not_hold_is_to_be_removed_and_no_one_is_said_to_have_added_it(repo, cli):
    # As an earlier Blueprint wrote it, before `parent` and `components` were dropped.
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, parent=None, components=[])
    _, reply = cli("record", "show", "auth")
    assert reply["hint"].endswith(
        "blueprint/auth/record.json does not fit the format this Blueprint reads and has to be repaired by hand. "
        "To fix in it: parent: remove this field; components: remove this field."
    )


@pytest.mark.parametrize(
    ("changes", "fix"),
    [
        ({"next_number": {"D": 1, "C": 1, "R": 1, "X": 2}}, "next_number.X: remove this field."),
        ({"": 1}, '"": remove this field.'),
        ({"[key]": 1}, "[key]: remove this field."),
    ],
)
def test_any_name_a_record_file_may_not_hold_is_named_as_one_to_remove(repo, cli, changes, fix):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, **changes)
    _, reply = cli("record", "show", "auth")
    assert reply["hint"].endswith(f"To fix in it: {fix}")


def test_an_unknown_field_in_the_input_is_not_said_to_be_one_to_remove(repo, cli):
    # It is often a misspelt field, which has to be corrected.
    _, reply = cli("tree", "init", stdin=AUTH | {"nmae": "Sign-in"})
    assert "nmae: Extra inputs are not permitted" in reply["message"]


def test_a_record_file_no_blueprint_writes_is_said_to_be_changed_outside_it(repo, cli):
    cli("tree", "init", stdin=AUTH)
    record_file(repo).write_text("{")
    _, reply = cli("record", "show", "auth")
    assert "was changed outside Blueprint" in reply["hint"]


@pytest.mark.parametrize("text", ["{", "[]", "null", "5", ""])
def test_a_record_file_that_is_not_a_json_object_is_refused(repo, cli, text):
    cli("tree", "init", stdin=AUTH)
    record_file(repo).write_text(text)
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "blueprint/auth/record.json" in reply["message"]


@pytest.mark.parametrize("encoded", [lambda text: b"\xef\xbb\xbf" + text.encode(), lambda text: text.encode("utf-16")])
def test_a_record_file_is_utf8_without_a_byte_order_mark(repo, cli, encoded):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, schema_version=2)
    record_file(repo).write_bytes(encoded(record_file(repo).read_text()))
    code, reply = cli("record", "show", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "is not valid JSON" in reply["message"]


def test_a_record_from_a_newer_blueprint_asks_for_an_update(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, schema_version=2, something_new=True)
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "environment"
    assert "update" in reply["hint"]


def test_a_counter_at_or_below_an_existing_unit_is_a_conflict(repo, cli):
    cli("tree", "init", stdin=AUTH)
    add_unit(repo, "C001")
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "conflict"
    assert "next_number.C has to be 2" in reply["hint"]


def test_a_folder_named_like_a_record_file_is_no_record(repo, cli):
    record_file(repo).mkdir(parents=True)
    code, reply = cli("record", "show", "auth")
    assert (code, reply["error"]) == (1, "not_found")
    assert "none yet" in reply["hint"]
    code, reply = cli("tree", "init", stdin=AUTH)
    assert (code, reply["error"]) == (1, "environment")


def test_a_unit_created_while_the_record_is_loaded_is_no_conflict(repo, cli, monkeypatch):
    cli("tree", "init", stdin=AUTH)
    listing = store.unit_numbers

    def another_process_creates_a_unit_first(folder: Path) -> list[str]:
        edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
        add_unit(repo, "D001")
        return listing(folder)

    monkeypatch.setattr(store, "unit_numbers", another_process_creates_a_unit_first)
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert reply["record"]["next_number"]["D"] == 2


def test_an_unknown_record_with_no_tree_names_tree_init(repo, cli):
    code, reply = cli("record", "create", "--under", "blueprint", stdin=CLI_RECORD)
    assert (code, reply["error"]) == (1, "not_found")
    assert reply["hint"] == "Records here: none yet. `blueprint tree init` creates the top record of the tree."
    assert not (repo / "blueprint").exists()
