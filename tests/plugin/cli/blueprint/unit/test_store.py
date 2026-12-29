import json

import pytest

from tests.plugin.cli.blueprint.support import AUTH, UNIT, add_unit, edit_record, unit_file


def test_a_folder_named_like_a_unit_is_not_a_unit(repo, cli):
    cli("tree", "init", stdin=AUTH)
    (repo / "blueprint" / "auth" / "D001.json").mkdir()
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert reply["units"] == {}


def test_a_unit_file_holds_its_id_and_its_written_fields(repo, cli):
    cli("tree", "init", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"of": "D001"})
    assert json.loads(unit_file(repo, "D001").read_text()) == {"id": "D001"} | UNIT
    assert json.loads(unit_file(repo, "C001").read_text()) == {"id": "C001"} | UNIT | {"of": "D001"}
    assert list(json.loads(unit_file(repo, "D001").read_text())) == ["id", "title", "statement", "why"]


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("{", "Invalid JSON"),
        ("[]", "input"),
        (json.dumps({"id": "D001"} | UNIT | {"title": "x" * 89}), "it has 89"),
        (json.dumps({"id": "D001"} | UNIT | {"extra": 1}), "extra:"),
        (json.dumps(UNIT), "id:"),
        (json.dumps({"id": "D001.1"} | UNIT), "id:"),
        (json.dumps({"id": "D001"} | UNIT | {"of": 3}), "of:"),
        (json.dumps({"id": "D001"} | UNIT | {"topic": "testing"}), "topic:"),
        (json.dumps({"id": "D001"} | UNIT | {"section": "failure"}), "section:"),
        (json.dumps({"id": "D001"} | UNIT | {"of": "D009", "topic": "data"}), "topic:"),
        (
            json.dumps({"id": "D002"} | UNIT),
            "id: D002 is not D001, the unit its file name says; take the text of D001 from git",
        ),
        (json.dumps({"id": "C001"} | UNIT), "id: C001 is not D001"),
    ],
)
def test_a_unit_file_that_does_not_fit_the_model_is_named_as_faulty_when_read(repo, cli, text, named):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    code, reply = cli("record", "show", "auth")
    assert (code, reply["status"]) == (0, "partial")
    assert reply["units"] == {}
    assert list(reply["faulty"]) == ["D001"]
    assert named in reply["faulty"]["D001"]["problems"]


def test_the_sound_units_are_returned_and_every_faulty_one_is_named_beside_them(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 4, "C": 2, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002", title="x" * 100, why="")
    unit_file(repo, "D003").write_text("not json")
    add_unit(repo, "C001", id="C001", of="D1")
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert list(reply["units"]) == ["D001"]
    faulty = reply["faulty"]
    assert set(faulty) == {"D002", "D003", "C001"}
    for expected in ("title:", "it has 100", "why:"):
        assert expected in faulty["D002"]["problems"]
    assert "of:" in faulty["C001"]["problems"]


def test_a_faulty_unit_comes_with_what_its_file_holds_and_how_to_repair_it(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 4, "C": 1, "R": 1})
    long = add_unit(repo, "D001", title="x" * 100)
    unit_file(repo, "D002").write_text("<<<<<<< not json")
    add_unit(repo, "D003", id="D003.01")
    _, reply = cli("record", "show", "auth")
    faulty = reply["faulty"]
    assert set(faulty) == {"D001", "D002", "D003"}
    # The hint says once how each of them is repaired.
    assert reply["hint"].count("A unit in `faulty`:") == 1
    assert "`blueprint record show auth --unit <number>`" in reply["hint"]
    assert "`blueprint unit revise auth --unit <number>`" in reply["hint"]
    # What a file holds comes only for a unit asked for by name.
    assert all("content" not in unit for unit in faulty.values())
    _, reply = cli("record", "show", "auth", "--unit", "D001", "--unit", "D002")
    assert reply["faulty"]["D001"]["content"] == long
    assert reply["faulty"]["D002"]["content"] == "<<<<<<< not json"


def test_a_record_with_no_faulty_unit_says_nothing_about_faulty_ones(repo, cli):
    cli("tree", "init", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    _, reply = cli("record", "show", "auth")
    assert reply["status"] == "ok"
    assert "faulty" not in reply
    assert "hint" not in reply


def test_a_hand_written_file_with_explicit_null_of_is_read_as_no_of(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", of=None)
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert "of" not in reply["units"]["D001"]


@pytest.mark.parametrize("text", ['{"id": "D001", "title": "t", "statement": "s", "why": NaN}', "Infinity"])
def test_a_faulty_file_with_a_number_that_is_not_json_comes_back_as_its_text(repo, cli, text):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    code, reply = cli("record", "show", "auth", "--unit", "D001")
    assert code == 0, reply
    assert reply["faulty"]["D001"]["content"] == text


@pytest.mark.parametrize("text", ['{"id": "D001", "title": "t", "statement": "s", "why": 1e999}', "-1e999"])
def test_a_faulty_file_with_a_number_too_large_to_hold_comes_back_as_its_text(repo, cli, text):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    code, reply = cli("record", "show", "auth", "--unit", "D001")
    assert code == 0, reply
    assert reply["faulty"]["D001"]["content"] == text
