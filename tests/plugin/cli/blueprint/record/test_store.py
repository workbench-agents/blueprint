from pathlib import Path

import pytest

from blueprint.record import loaded
from tests.plugin.cli.blueprint.support import AUTH, add_unit, edit_record, record_file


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
    listing = loaded.unit_numbers

    def another_process_creates_a_unit_first(folder: Path) -> list[str]:
        edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
        add_unit(repo, "D001")
        return listing(folder)

    monkeypatch.setattr(loaded, "unit_numbers", another_process_creates_a_unit_first)
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert reply["record"]["next_number"]["D"] == 2
