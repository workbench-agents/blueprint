import json

import pytest

from tests.plugin.cli.blueprint.support import (
    UNIT,
    add_unit,
    edit_record,
    outline_file,
    refused_as_damaged,
    unit_file,
)
from tests.plugin.cli.blueprint.unit.support import counters, titled


def test_revise_overwrites_the_unit_and_keeps_its_id(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", of="D001"))
    before = counters(repo)
    changed = {"title": "two, reworded", "statement": "Another statement.", "why": "Another reason."}
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=changed)
    assert code == 0, reply
    assert reply["unit"] == {"id": "D002"} | changed
    assert reply["folder"] == str(auth)
    assert json.loads(unit_file(repo, "D002").read_text()) == {"id": "D002"} | changed
    assert counters(repo) == before


def test_revise_changes_no_file_but_the_units_own(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", of="D001", why="As [[D001]] says."))
    before = {path: path.read_bytes() for path in auth.parent.rglob("*") if path.is_file()}
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=titled("one, reworded"))
    assert code == 0, reply
    after = {path: path.read_bytes() for path in auth.parent.rglob("*") if path.is_file()}
    assert {path for path in before | after if before.get(path) != after.get(path)} == {unit_file(repo, "D001")}


def test_revise_writes_the_unit_it_belongs_to(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two"))
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("two", of="D001"))
    assert code == 0, reply
    assert json.loads(unit_file(repo, "D002").read_text())["of"] == "D001"


def test_revising_twice_changes_nothing(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    changed = UNIT | {"why": "Another reason."}
    _, first = cli("unit", "revise", "auth", "--unit", "D001", stdin=changed)
    written = unit_file(repo, "D001").read_text()
    code, second = cli("unit", "revise", "auth", "--unit", "D001", stdin=changed)
    assert code == 0, second
    assert second == first
    assert unit_file(repo, "D001").read_text() == written


def test_revise_refuses_a_title_another_unit_of_its_kind_has(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two"))
    written = unit_file(repo, "D002").read_text()
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("one"))
    assert (code, reply["error"]) == (1, "conflict")
    assert "D001" in reply["message"]
    assert unit_file(repo, "D002").read_text() == written


def test_a_revised_title_is_compared_with_the_units_of_its_own_kind_alone(auth, cli):
    for kind, title in (("D", "one"), ("C", "two"), ("C", "three")):
        cli("unit", "create", "auth", "--kind", kind, stdin=titled(title))
    code, reply = cli("unit", "revise", "auth", "--unit", "C002", stdin=titled("two"))
    assert (code, reply["error"]) == (1, "conflict")
    assert "C001" in reply["message"]
    assert cli("unit", "revise", "auth", "--unit", "C002", stdin=titled("one"))[0] == 0


def test_a_unit_cannot_belong_to_itself(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"of": "D001"})
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "of: D001 cannot belong to itself" in reply["message"]


@pytest.mark.parametrize("last", ["D002", "D003"])
def test_a_unit_cannot_belong_to_one_beneath_it(repo, auth, cli, last):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", of="D001"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("three", of="D002"))
    written = unit_file(repo, "D001").read_text()
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=titled("one", of=last))
    assert (code, reply["error"]) == (1, "invalid_input")
    assert f"of: {last} already belongs to D001" in reply["message"]
    assert unit_file(repo, "D001").read_text() == written


def test_revise_checks_of_like_create(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"of": "C001"})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "has no unit C001" in reply["message"]


def test_a_revise_refused_for_its_of_leaves_the_unit_as_it_was(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    written = unit_file(repo, "D001").read_text()
    code, _ = cli("unit", "revise", "auth", "--unit", "D001", stdin=titled("two", of="D009"))
    assert code == 1
    assert unit_file(repo, "D001").read_text() == written


def test_revising_a_unit_that_is_not_there_names_the_ones_that_are(auth, cli):
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT)
    assert (code, reply["error"]) == (1, "not_found")
    assert "none yet" in reply["hint"]

    cli("unit", "create", "auth", "--kind", "C", stdin=UNIT)
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT)
    assert (code, reply["error"]) == (1, "not_found")
    assert "D001" in reply["message"]
    assert str(auth) in reply["message"]
    assert "C001" in reply["hint"]
    assert "blueprint unit create auth" in reply["hint"]
    assert sorted(path.name for path in auth.glob("*.json")) == ["C001.json", "next-C.json", "record.json"]


def test_revise_repairs_each_of_several_damaged_units_and_keeps_its_id(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", id="D001", title="x" * 100)
    add_unit(repo, "D002", why="")
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=titled("short"))
    assert (code, reply["status"], reply["unit"]["id"]) == (0, "ok", "D001")
    refused_as_damaged(cli("record", "show", "auth"), "blueprint/auth/D002.json")
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("also short"))
    assert (code, reply["status"]) == (0, "ok")
    assert list(cli("record", "show", "auth")[1]["units"]) == ["D001", "D002"]


def test_a_title_a_damaged_unit_has_is_a_conflict_only_once_that_one_is_repaired(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", id="D001", title="one", why="")
    add_unit(repo, "D002", id="D002", title="two")
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("one"))[0] == 0
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=titled("one"))
    assert (code, reply["error"]) == (1, "conflict")


@pytest.mark.parametrize(
    "text", ["{", "[]", json.dumps(UNIT), json.dumps({"id": "D002"} | UNIT), json.dumps({"id": "D001.01"} | UNIT)]
)
def test_a_damaged_unit_is_revised_whatever_its_file_holds(repo, auth, cli, text):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT)
    assert (code, reply["status"]) == (0, "ok")
    assert json.loads(unit_file(repo, "D001").read_text()) == {"id": "D001"} | UNIT


def test_a_unit_that_cites_a_damaged_one_is_revised(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text("{")
    add_unit(repo, "D002")
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"why": "As [[D001]] says."})
    assert code == 0, reply


def test_the_repair_of_a_damaged_unit_is_refused_until_its_place_is_right(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", title="", topic="interface", section="gone")
    revise = ("unit", "revise", "auth", "--unit", "D001")
    code, reply = cli(*revise, stdin=UNIT | {"topic": "interface", "section": "gone"})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert cli(*revise, stdin=UNIT | {"topic": "interface"})[0] == 0


@pytest.mark.parametrize("place", [{}, {"topic": "purpose"}])
def test_a_unit_is_revised_only_once_a_damaged_outline_is_repaired(repo, auth, cli, place):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", title="x" * 100)
    outline_file(repo).write_text("{")
    revise = ("unit", "revise", "auth", "--unit", "D001")
    refused_as_damaged(cli(*revise, stdin=UNIT | place), "blueprint/auth/outline.json")
    assert cli("outline", "revise", "auth", stdin={})[0] == 0
    assert cli(*revise, stdin=UNIT | place)[0] == 0


def test_revise_moves_a_unit_to_another_place_and_takes_its_place_away(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "data"})
    failure = {"topic": "interface", "section": "failure"}
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | failure)
    assert code == 0, reply
    assert json.loads(unit_file(repo, "D001").read_text()) == {"id": "D001"} | UNIT | failure
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT)
    assert code == 0, reply
    assert json.loads(unit_file(repo, "D001").read_text()) == {"id": "D001"} | UNIT


def test_a_unit_cannot_cite_itself(three, cli):
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them", why="As [[D002]] says."))
    assert code == 1
    assert "[[D002]] is the unit itself" in reply["message"]
