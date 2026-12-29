import json

import pytest

from tests.plugin.cli.blueprint.support import (
    AUTH,
    UNIT,
    add_unit,
    edit_record,
    refused_as_damaged,
    unit_file,
)


def damaged(cli) -> list[dict]:
    return [issue for issue in cli("record", "validate", "auth")[1]["issues"] if "damaged" in issue]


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
            "id: D002 is not D001, the unit its file name says",
        ),
        (json.dumps({"id": "C001"} | UNIT), "id: C001 is not D001"),
    ],
)
def test_a_unit_file_that_does_not_fit_the_model_is_returned_as_damaged_by_validate_alone(repo, cli, text, named):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    refused_as_damaged(cli("record", "show", "auth"), "blueprint/auth/D001.json")
    [issue] = damaged(cli)
    assert (issue["unit"], issue["kind"], issue["damaged"]) == ("D001", "unit_file", True)
    assert named in issue["problem"]


def test_every_damaged_unit_is_named_at_once_and_a_healthy_one_can_still_be_read(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 4, "C": 2, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002", title="x" * 100, why="")
    unit_file(repo, "D003").write_text("not json")
    add_unit(repo, "C001", id="C001", of="D1")
    files = [f"blueprint/auth/{number}.json" for number in ("D002", "D003", "C001")]
    refused_as_damaged(cli("record", "show", "auth"), *files)
    code, reply = cli("record", "show", "auth", "--unit", "D001")
    assert (code, list(reply["units"])) == (0, ["D001"])
    problems = {issue["unit"]: issue["problem"] for issue in damaged(cli)}
    assert set(problems) == {"D002", "D003", "C001"}
    for expected in ("title:", "it has 100", "why:"):
        assert expected in problems["D002"]
    assert "of:" in problems["C001"]


def test_a_damaged_unit_comes_with_what_its_file_holds_and_how_to_repair_it(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 4, "C": 1, "R": 1})
    long = add_unit(repo, "D001", title="x" * 100)
    unit_file(repo, "D002").write_text("<<<<<<< not json")
    unit_file(repo, "D003").write_text("null")
    found = damaged(cli)
    # A file that holds null still says what it holds.
    assert [issue["content"] for issue in found] == [long, "<<<<<<< not json", None]
    for issue, number in zip(found, ("D001", "D002", "D003"), strict=True):
        assert issue["fix"].startswith(f"Send all the fields of {number} but `id`, corrected from what `content` holds")
        assert f"`blueprint unit revise auth --unit {number}`" in issue["fix"]
    # Nothing is written: the wrapper is only in the reply.
    assert unit_file(repo, "D002").read_text() == "<<<<<<< not json"


def test_a_hand_written_file_with_explicit_null_of_is_read_as_no_of(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", of=None)
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
    assert "of" not in reply["units"]["D001"]


@pytest.mark.parametrize(
    "text",
    [
        '{"id": "D001", "title": "t", "statement": "s", "why": NaN}',
        "Infinity",
        '{"id": "D001", "title": "t", "statement": "s", "why": 1e999}',
        "-1e999",
    ],
)
def test_a_damaged_file_with_a_number_a_reply_cannot_hold_comes_back_as_its_text(repo, cli, text):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    assert [issue["content"] for issue in damaged(cli)] == [text]


@pytest.mark.parametrize("changes", [{}, {"title": "x" * 100}])
def test_a_unit_whose_file_holds_another_unit_is_repaired_from_git_and_not_from_its_content(repo, cli, changes):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", id="D002", **changes)
    [issue] = damaged(cli)
    assert "take the text of D001 from git" in issue["fix"]
    assert "do not send what `content` holds" in issue["fix"]
