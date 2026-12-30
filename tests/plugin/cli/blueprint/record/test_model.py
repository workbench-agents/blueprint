import pytest

from tests.plugin.cli.blueprint.support import AUTH


def test_every_failing_field_is_named_at_once_and_nothing_is_written(repo, cli):
    code, reply = cli("tree", "init", stdin={"name": "x" * 81, "short_name": "../Auth", "types": []})
    assert code == 1
    assert reply["error"] == "invalid_input"
    for expected in ("name:", "at most 80", "it has 81", "short_name:", "types:"):
        assert expected in reply["message"]
    assert not (repo / "blueprint").exists()


def test_an_empty_text_and_a_short_name_that_is_too_long_are_told_what_they_have_to_be(repo, cli):
    _, reply = cli("tree", "init", stdin=AUTH | {"name": "", "short_name": "a" * 41})
    assert "name: String should have at least 1 character (it has 0)" in reply["message"]
    assert "short_name: String should match pattern '^[a-z][a-z0-9-]{0,39}$'" in reply["message"]


@pytest.mark.parametrize(("name", "count"), [("   ", 0), (" " * 20 + "x" * 81, 81)])
def test_the_spaces_at_the_edges_of_a_text_are_not_counted(repo, cli, name, count):
    _, reply = cli("tree", "init", stdin=AUTH | {"name": name})
    assert f"(it has {count})" in reply["message"]


@pytest.mark.parametrize(
    ("new", "named"),
    [
        (AUTH | {"next_number": {"D": 5, "C": 1, "R": 1}}, "next_number"),
        (AUTH | {"schema_version": 1}, "schema_version"),
        (AUTH | {"status": "planned"}, "status"),
        (AUTH | {"types": ["system"], "components": ["cli"]}, "components"),
        (AUTH | {"parent": "blueprint"}, "parent"),
        (AUTH | {"types": ["code", "code"]}, "types"),
        (AUTH | {"name": "   "}, "name"),
        (AUTH | {"name": "Sign\u0000in"}, "name"),
        (AUTH | {"short_name": "a" * 41}, "short_name"),
        ([AUTH], "input"),
    ],
)
def test_a_field_the_caller_may_not_set_or_set_wrongly_is_refused(repo, cli, new, named):
    code, reply = cli("tree", "init", stdin=new)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert f"{named}:" in reply["message"]


def test_only_the_wrong_field_is_reported(repo, cli):
    new = {"name": "x", "short_name": "sys", "types": ["system", "system"]}
    _, reply = cli("tree", "init", stdin=new)
    assert "types:" in reply["message"]
    assert "name:" not in reply["message"]


def test_the_schema_holds_only_the_fields_the_caller_writes(cli):
    code, reply = cli("record", "schema")
    assert code == 0
    fields = reply["schema"]["properties"]
    assert set(fields) == {"name", "short_name", "types"}
    assert all("description" in field for field in fields.values())
    assert reply["schema"]["properties"]["name"]["maxLength"] == 80
