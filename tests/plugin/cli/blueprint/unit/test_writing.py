from pathlib import Path

import pytest

from blueprint.unit import store as unit_store
from blueprint.unit.model import UnitFile
from tests.plugin.cli.blueprint.support import (
    UNIT,
    lock_is_held,
    unit_file,
)
from tests.plugin.cli.blueprint.unit.support import titled


@pytest.mark.parametrize(
    ("place", "problem"),
    [
        ({"topic": "flow"}, "the record's types do not require the topic flow"),
        ({"topic": "interface", "section": "trigger"}, "the topic interface has no section trigger"),
        ({"topic": "scope", "section": "failure"}, "the topic scope has no section failure"),
        ({"topic": "interface", "section": "Failure"}, "the topic interface has no section Failure"),
    ],
)
@pytest.mark.parametrize("verb", ["create", "revise"])
def test_a_place_the_record_does_not_allow_is_refused_with_the_places_it_allows(repo, auth, cli, place, problem, verb):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    written = unit_file(repo, "D001").read_text()
    flags = ["--kind", "D"] if verb == "create" else ["--unit", "D001"]
    code, reply = cli("unit", verb, "auth", *flags, stdin=titled("placed") | place)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert f"Its place: {problem}." in reply["message"]
    assert "The places auth allows: purpose, scope, interface, interface / failure, data." in reply["hint"]
    assert "outline revise auth" in reply["hint"]
    assert unit_file(repo, "D001").read_text() == written
    assert not unit_file(repo, "D002").exists()


@pytest.mark.parametrize("verb", ["create", "revise"])
def test_a_unit_is_written_under_the_record_folders_lock(repo, auth, cli, monkeypatch, verb):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    seen: list[bool] = []
    write = unit_store.write_unit

    def probed(folder: Path, unit: UnitFile) -> None:
        seen.append(lock_is_held(folder))
        write(folder, unit)

    monkeypatch.setattr(unit_store, "write_unit", probed)
    flags = ["--kind", "D"] if verb == "create" else ["--unit", "D001"]
    code, reply = cli("unit", verb, "auth", *flags, stdin=titled("placed", topic="data"))
    assert code == 0, reply
    assert seen == [True]


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"statement": "See [[D009]]."}, "statement: [[D009]] names no unit: the record has no unit D009"),
        (
            {"why": "See [[billing:D002]]."},
            "why: [[billing:D002]] names no unit: the record 'billing' has no unit D002",
        ),
        ({"why": "See [[nobody:D001]]."}, "there is no record named 'nobody'"),
        ({"statement": "See [[auth:D001]]."}, "statement: [[auth:D001]] names this record; write [[D001]]"),
        ({"statement": "See [[D001.01]]."}, "statement: [[D001.01]] names no unit; a link is [[D003]]"),
        ({"statement": "See [[the record]]."}, "[[the record]] names no unit"),
        ({"statement": "See [[D001."}, "statement: a [[ or ]] opens or closes no link"),
        ({"why": "See D001]]."}, "why: a [[ or ]] opens or closes no link"),
        ({"title": "As [[D001]]"}, "title: a title holds no link"),
    ],
)
@pytest.mark.parametrize("verb", ["create", "revise"])
def test_a_link_that_names_no_unit_is_refused_and_nothing_is_written(billing, repo, cli, fields, problem, verb):
    before = {path: path.read_bytes() for path in billing.parent.rglob("*") if path.is_file()}
    flags = ["--kind", "C"] if verb == "create" else ["--unit", "D002"]
    code, reply = cli("unit", verb, "auth", *flags, stdin=titled("Linked") | fields)
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    assert problem in reply["message"]
    assert "[[auth:D003]]" in reply["hint"]
    assert {path: path.read_bytes() for path in billing.parent.rglob("*") if path.is_file()} == before


def test_each_of_several_wrong_links_is_named_at_once(auth, cli):
    code, reply = cli(
        "unit", "create", "auth", "--kind", "D", stdin=UNIT | {"statement": "[[D008]]", "why": "[[D009]]"}
    )
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "[[D008]]" in reply["message"]
    assert "[[D009]]" in reply["message"]
