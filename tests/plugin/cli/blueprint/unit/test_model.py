import json

import pytest

from blueprint.unit.model import UNIT_NUMBER, UNIT_NUMBER_SHAPE, Kind
from tests.plugin.cli.blueprint.support import AUTH, UNIT, unit_file


@pytest.mark.parametrize("unit", ["D001", "C042", "R999", "D100", "D1000"])
def test_a_unit_number_is_a_kind_and_a_padded_number(unit):
    assert UNIT_NUMBER.fullmatch(unit)


@pytest.mark.parametrize("unit", ["D000", "D1", "X001", "d001", "D0001", "D\u0660\u0660\u0661", "D001.json"])
def test_any_other_spelling_is_not_a_unit_number(unit):
    assert not UNIT_NUMBER.fullmatch(unit)


def test_the_shape_of_a_number_names_the_kinds_as_a_list():
    assert UNIT_NUMBER_SHAPE.startswith("D, C or R and a number")


def create(cli, unit: object) -> tuple[int, dict]:
    cli("tree", "init", stdin=AUTH)
    return cli("unit", "create", "auth", "--kind", "D", stdin=unit)


@pytest.mark.parametrize(("field", "length"), [("title", 88), ("statement", 330), ("why", 330)])
def test_a_text_a_little_over_its_limit_is_accepted(repo, cli, field, length):
    code, reply = create(cli, UNIT | {field: "x" * length})
    assert code == 0, reply
    assert reply["unit"][field] == "x" * length


@pytest.mark.parametrize(("field", "limit", "count"), [("title", 80, 89), ("title", 80, 500), ("why", 300, 331)])
def test_a_text_further_over_states_the_limit_and_the_count_and_nothing_else(repo, cli, field, limit, count):
    code, reply = create(cli, UNIT | {field: "x" * count})
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert f"{field}: String should have at most {limit} characters (it has {count})" in reply["message"]
    told = reply["message"] + reply["hint"]
    for trace in (str(limit + limit // 10), "10%", "toleran", "percent"):
        assert trace not in told
    assert not unit_file(repo, "D001").exists()


def test_a_statement_further_over_its_limit_is_refused(repo, cli):
    code, reply = create(cli, UNIT | {"statement": "x" * 331})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "statement: String should have at most 300 characters (it has 331)" in reply["message"]


def test_every_failing_field_is_named_at_once(repo, cli):
    code, reply = create(cli, {"title": "x" * 200, "statement": "", "of": "D1", "topic": "auth"})
    assert code == 1
    for expected in ("title:", "it has 200", "statement:", "why:", "of:", "topic:"):
        assert expected in reply["message"]


@pytest.mark.parametrize(
    ("unit", "named"),
    [
        (UNIT | {"title": "   "}, "title"),
        (UNIT | {"statement": "two\nlines"}, "statement"),
        (UNIT | {"why": "a\u0000b"}, "why"),
        (UNIT | {"title": 5}, "title"),
        (UNIT | {"of": "D003.01"}, "of"),
        (UNIT | {"id": "D001"}, "id"),
        (UNIT | {"topic": "testing"}, "topic"),
        (UNIT | {"topic": "Purpose"}, "topic"),
        ({key: value for key, value in UNIT.items() if key != "why"}, "why"),
        ([UNIT], "input"),
    ],
)
def test_a_field_the_caller_may_not_set_or_set_wrongly_is_refused(repo, cli, unit, named):
    code, reply = create(cli, unit)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert f"{named}:" in reply["message"]
    assert "unit schema" in reply["hint"]


def test_the_schema_holds_the_written_fields_with_their_limits_and_the_kinds(cli):
    code, reply = cli("unit", "schema")
    assert code == 0
    fields = reply["schema"]["properties"]
    assert set(fields) == {"title", "statement", "why", "of", "topic", "section"}
    assert set(reply["schema"]["required"]) == {"title", "statement", "why"}
    assert [fields[name]["maxLength"] for name in ("title", "statement", "why")] == [80, 300, 300]
    assert all("description" in field for field in fields.values())
    assert reply["kinds"] == {kind.value: kind.about for kind in Kind}
    told = json.dumps(reply["schema"])
    for trace in ("88", "330", "10%", "toleran", "percent"):
        assert trace not in told


def test_a_section_without_its_topic_is_refused(repo, cli):
    code, reply = create(cli, UNIT | {"section": "failure"})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "section: Value error, a section is named with its topic" in reply["message"]


@pytest.mark.parametrize("place", [{"topic": "purpose"}, {"topic": "interface", "section": "failure"}])
def test_a_unit_with_of_names_no_topic_since_it_sits_where_its_parent_does(repo, cli, place):
    create(cli, UNIT | {"title": "parent"})
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"of": "D001"} | place)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "topic: Value error, a unit with of sits where the unit it belongs to does" in reply["message"]
    assert not unit_file(repo, "C001").exists()


def test_a_topic_that_fails_its_own_check_is_the_one_reported(repo, cli):
    code, reply = create(cli, UNIT | {"topic": "testing", "section": "failure"})
    assert code == 1
    assert "topic:" in reply["message"]
    assert "section:" not in reply["message"]
