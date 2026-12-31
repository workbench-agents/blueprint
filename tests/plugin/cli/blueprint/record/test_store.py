import re
from pathlib import Path

import pytest

from blueprint.record import loaded
from tests.plugin.cli.blueprint.support import (
    AUTH,
    COUNTERS,
    UNIT,
    add_unit,
    counter_file,
    edit_record,
    record_file,
)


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
    ("text", "named", "hint"),
    [
        ("<<<<<<< HEAD", "is not valid JSON", "outside Blueprint"),
        ("[]", "is not a valid counter file", "To fix in it: "),
        ("{}", "is not a valid counter file", "next_number: Field required"),
        ('{"next_number": 0}', "is not a valid counter file", "next_number: "),
        ('{"next_number": "2"}', "is not a valid counter file", "next_number: "),
        ('{"next_number": 2, "kind": "D"}', "is not a valid counter file", "kind: remove this field"),
    ],
)
def test_a_counter_file_that_cannot_be_used_is_refused_and_validated_with_the_same_words(repo, cli, text, named, hint):
    cli("tree", "init", stdin=AUTH)
    counter_file(repo, "D").write_text(text)
    code, reply = cli("record", "show", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert reply["message"].startswith(f"{counter_file(repo, 'D')} {named}")
    assert hint in reply["hint"]
    _, found = cli("record", "validate", "auth")
    assert found["issues"] == [
        {"file": "next-D.json", "kind": "counter", "problem": reply["message"], "fix": reply["hint"]}
    ]


def test_an_unknown_field_in_the_input_is_not_said_to_be_one_to_remove(repo, cli):
    # It is often a misspelt field, which has to be corrected.
    _, reply = cli("tree", "init", stdin=AUTH | {"nmae": "Sign-in"})
    assert "nmae: Extra inputs are not permitted" in reply["message"]


def test_a_record_file_no_blueprint_writes_is_said_to_be_changed_outside_it(repo, cli):
    cli("tree", "init", stdin=AUTH)
    record_file(repo).write_text("{")
    _, reply = cli("record", "show", "auth")
    assert "was changed outside Blueprint" in reply["hint"]


@pytest.mark.parametrize(
    ("changes", "outside"),
    [(None, True), (COUNTERS, True), ({"types": ["widget"]}, False), ({"short_name": "b"}, False)],
)
def test_no_write_to_a_record_goes_on_until_the_user_has_repaired_its_file(repo, cli, changes, outside):
    cli("tree", "init", stdin=AUTH | {"types": ["system", "code"]})
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    if changes is None:
        record_file(repo).write_text("{")
    elif changes is COUNTERS:
        edit_record(repo, next_number=COUNTERS)
    else:
        edit_record(repo, **changes)
    file = counter_file(repo, "D") if changes is COUNTERS else record_file(repo)
    before = {path: path.read_bytes() for path in repo.rglob("*.json")}
    for *argv, sent in (
        ("unit", "create", "auth", "--kind", "D", UNIT | {"title": "Another"}),
        ("unit", "revise", "auth", "--unit", "D001", UNIT | {"title": "Another"}),
        ("unit", "link", "auth", "--unit", "D001", {"anchors": [{"file": "a.py", "start": 1, "end": 1}]}),
        ("outline", "revise", "auth", {}),
        ("record", "create", "--under", "auth", AUTH | {"short_name": "billing"}),
    ):
        code, reply = cli(*argv, stdin=sent)
        assert (code, reply["error"]) in {(1, "invalid_input"), (1, "conflict")}, reply
        assert str(file) in reply["message"]
        assert re.match(r"Tell the user that .* has to (be|hold) ", reply["hint"])
        assert ("outside Blueprint" in reply["hint"]) is outside
    assert {path: path.read_bytes() for path in repo.rglob("*.json")} == before


def test_a_wrong_or_missing_field_of_a_record_file_is_told_with_what_is_wrong_with_it(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, types="code", schema_version=0)
    _, reply = cli("record", "show", "auth")
    assert "types: Input should be a valid array" in reply["hint"]
    assert "schema_version: " in reply["hint"]
    assert "remove this field" not in reply["hint"]


@pytest.mark.parametrize("text", ["{", "[]", "null", "5", ""])
def test_a_record_file_that_is_not_a_json_object_is_refused(repo, cli, text):
    cli("tree", "init", stdin=AUTH)
    record_file(repo).write_text(text)
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "blueprint/auth/record.json" in reply["message"]


def test_a_counter_at_or_below_an_existing_unit_is_a_conflict(repo, cli):
    cli("tree", "init", stdin=AUTH)
    add_unit(repo, "C001")
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "conflict"
    assert 'next-C.json was removed outside Blueprint: it has to be there and hold {"next_number": 2}.' in reply["hint"]


def test_a_counter_above_only_some_of_the_units_is_a_conflict_too(repo, cli):
    # A merge of two branches can leave the lower counter.
    cli("tree", "init", stdin=AUTH)
    for number in ("D001", "D002"):
        add_unit(repo, number)
    edit_record(repo, next_number=COUNTERS | {"D": 2})
    code, reply = cli("record", "show", "auth")
    assert (code, reply["error"]) == (1, "conflict")
    assert 'next-D.json was changed outside Blueprint: it has to hold {"next_number": 3}.' in reply["hint"]


@pytest.mark.parametrize("changes", [None, {"short_name": "billing"}, {"types": ["widget"]}])
def test_a_refusal_about_a_record_file_names_it_by_its_full_path(repo, cli, changes):
    cli("tree", "init", stdin=AUTH)
    add_unit(repo, "D001")
    if changes is None:
        record_file(repo).write_text("<<<<<<< HEAD")
    else:
        edit_record(repo, **changes)
    _, reply = cli("record", "show", "auth")
    assert reply["message"].startswith(f"{record_file(repo)} ")


def test_a_refusal_about_a_counter_names_its_file_by_its_full_path(repo, cli):
    cli("tree", "init", stdin=AUTH)
    add_unit(repo, "D001")
    _, reply = cli("record", "show", "auth")
    assert reply["message"].startswith(f"{counter_file(repo, 'D')}, ")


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
    assert list(reply["units"]) == ["D001"]
