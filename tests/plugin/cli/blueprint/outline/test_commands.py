import json
from pathlib import Path

import pytest

from blueprint.outline import store
from blueprint.outline.model import Outline
from tests.plugin.cli.blueprint.support import (
    AUTH,
    NO_DATA,
    RETRIES,
    add_unit,
    edit_record,
    lock_is_held,
    outline_file,
    unit_file,
)


def test_revise_writes_the_whole_outline_and_returns_it_with_the_folder(repo, auth, cli):
    outline = {"declared_sections": [RETRIES], "not_applicable": [NO_DATA]}
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert code == 0, reply
    assert reply["outline"] == outline
    assert reply["folder"] == str(repo / "blueprint" / "auth")
    assert json.loads(outline_file(repo).read_text()) == outline


def test_several_sections_of_one_topic_are_declared_and_marked_together(repo, cli):
    cli("tree", "init", stdin=AUTH | {"types": ["skill"]})
    marks = [{"topic": "interface", "section": name, "reason": "Not here."} for name in ("trigger", "failure")]
    outline = {"declared_sections": [RETRIES, RETRIES | {"section": "timeouts"}], "not_applicable": marks}
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert code == 0, reply
    assert json.loads(outline_file(repo).read_text()) == outline


def test_revise_replaces_the_outline_and_what_is_left_out_is_gone(repo, auth, cli):
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES], "not_applicable": [NO_DATA]})
    code, reply = cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    assert code == 0, reply
    assert json.loads(outline_file(repo).read_text()) == {"declared_sections": [RETRIES], "not_applicable": []}


def test_lists_left_out_are_written_and_returned_as_empty(repo, auth, cli):
    code, reply = cli("outline", "revise", "auth", stdin={})
    assert code == 0, reply
    assert reply["outline"] == {"declared_sections": [], "not_applicable": []}
    assert json.loads(outline_file(repo).read_text()) == reply["outline"]


def test_revising_twice_changes_nothing(repo, auth, cli):
    outline = {"declared_sections": [RETRIES], "not_applicable": [NO_DATA]}
    _, first = cli("outline", "revise", "auth", stdin=outline)
    written = outline_file(repo).read_text()
    code, second = cli("outline", "revise", "auth", stdin=outline)
    assert code == 0, second
    assert second == first
    assert outline_file(repo).read_text() == written


def test_the_outline_of_a_record_that_does_not_exist_is_not_found(repo, cli):
    code, reply = cli("outline", "revise", "billing", stdin={})
    assert (code, reply["error"]) == (1, "not_found")
    assert not (repo / "blueprint" / "billing").exists()


@pytest.mark.parametrize("name", ["../auth", "Auth", ".git", "a" * 41])
def test_a_malformed_record_name_is_refused(repo, cli, name):
    code, reply = cli("outline", "revise", name, stdin={})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "short name" in reply["hint"]


def test_nothing_on_standard_input_is_refused(repo, auth, cli):
    code, reply = cli("outline", "revise", "auth", stdin="")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "outline schema" in reply["hint"]


@pytest.mark.parametrize("argv", [["outline", "schema", "auth"], ["outline", "revise", "auth", "extra"]])
def test_an_extra_argument_is_refused(repo, auth, cli, argv):
    code, reply = cli(*argv, stdin={})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "Unexpected argument" in reply["message"]
    assert not outline_file(repo).exists()


def placed(cli, title: str, **place: str) -> None:
    unit = {"title": title, "statement": "A statement.", "why": "A reason."} | place
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=unit)
    assert code == 0, reply


@pytest.mark.parametrize(
    ("mark", "held"),
    [
        (NO_DATA, "not_applicable.0: data has units D001"),
        ({"topic": "interface", "reason": "No caller."}, "not_applicable.0: interface has units D002, D003"),
        (
            {"topic": "interface", "section": "failure", "reason": "Nothing fails."},
            "not_applicable.0: interface / failure has units D003",
        ),
    ],
)
def test_a_mark_on_a_place_that_has_units_is_a_conflict(repo, auth, cli, mark, held):
    placed(cli, "one", topic="data")
    placed(cli, "two", topic="interface")
    placed(cli, "three", topic="interface", section="failure")
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [mark]})
    assert (code, reply["error"]) == (1, "conflict")
    assert held in reply["message"]
    assert "unit revise auth --unit" in reply["hint"]
    assert not outline_file(repo).exists()


def test_a_declared_section_that_has_units_cannot_be_left_out(repo, auth, cli):
    other = RETRIES | {"section": "timeouts", "description": "How long a call may take."}
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES, other]})
    placed(cli, "one", topic="interface", section="retries")
    placed(cli, "two", topic="interface", section="retries")
    written = outline_file(repo).read_text()
    code, reply = cli("outline", "revise", "auth", stdin={})
    assert (code, reply["error"]) == (1, "conflict")
    assert "declared_sections: interface / retries is left out, but units D001, D002 sit in it" in reply["message"]
    assert "timeouts" not in reply["message"]
    assert outline_file(repo).read_text() == written
    code, reply = cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    assert code == 0, reply


def test_every_place_in_conflict_is_named(auth, cli):
    timeouts = RETRIES | {"section": "timeouts", "description": "How long a call may take."}
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES, timeouts]})
    placed(cli, "one", topic="data")
    placed(cli, "two", topic="scope")
    placed(cli, "three", topic="interface", section="timeouts")
    # The mark on purpose, on which no unit sits, is in no conflict.
    marks = [NO_DATA, *({"topic": topic, "reason": "Nothing to say."} for topic in ("purpose", "scope"))]
    revised = {"declared_sections": [RETRIES], "not_applicable": marks}
    code, reply = cli("outline", "revise", "auth", stdin=revised)
    assert (code, reply["error"]) == (1, "conflict")
    assert "not_applicable.0: data has units D001" in reply["message"]
    assert "not_applicable.2: scope has units D002" in reply["message"]
    assert "interface / timeouts is left out, but units D003 sit in it" in reply["message"]
    assert "purpose" not in reply["message"]


def test_a_damaged_outline_is_replaced_whatever_sits_in_it_and_validate_reports_what_lost_its_place(repo, auth, cli):
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    placed(cli, "one", topic="interface", section="retries")
    outline_file(repo).write_text("{")
    assert cli("outline", "revise", "auth", stdin={})[0] == 0
    [issue] = [issue for issue in cli("record", "validate", "auth")[1]["issues"] if issue["kind"] == "place"]
    assert issue["unit"] == "D001"
    assert cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})[0] == 0
    assert cli("record", "validate", "auth")[1]["valid"]


def test_a_mark_that_replaces_a_damaged_outline_is_not_held_to_units_and_validate_reports_each(repo, auth, cli):
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    placed(cli, "one", topic="interface", section="retries")
    placed(cli, "two", topic="data")
    outline_file(repo).write_text("{")
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert code == 0, reply
    issues = cli("record", "validate", "auth")[1]["issues"]
    assert [issue["unit"] for issue in issues if issue["kind"] == "place"] == ["D001", "D002"]


def test_a_unit_already_out_of_place_does_not_block_the_outline(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="interface", section="nowhere")
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert code == 0, reply


def test_a_folder_where_the_outline_file_should_be_is_named_in_the_refusal(repo, auth, cli):
    outline_file(repo).mkdir()
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert (code, reply["error"]) == (1, "environment")
    assert reply["message"].endswith(str(outline_file(repo)))
    assert outline_file(repo).is_dir()
    assert [path.name for path in outline_file(repo).parent.iterdir() if path.name.endswith(".tmp")] == []


def test_a_unit_already_in_a_marked_place_does_not_block_keeping_the_mark(repo, auth, cli):
    # As a merge of a branch that marked data with one that placed a unit there leaves it.
    cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="data")
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert code == 0, reply
    code, reply = cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES], "not_applicable": [NO_DATA]})
    assert code == 0, reply


def test_a_mark_the_outline_adds_is_held_to_a_unit_already_there(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="data")
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert (code, reply["error"]) == (1, "conflict")


@pytest.mark.parametrize(
    ("text", "outline"),
    [
        # A damaged file whose topic is none of the topics, with a section.
        (json.dumps({"id": "D001", "topic": "testing", "section": "x"}), {"not_applicable": [NO_DATA]}),
        # A sound unit under a topic the record's types do not require, with a section.
        (
            json.dumps({"id": "D001", "title": "t", "statement": "s", "why": "w", "topic": "flow", "section": "x"}),
            {},
        ),
        # A damaged file that names the very place to be marked.
        (json.dumps({"id": "D001", "topic": "data"}), {"not_applicable": [NO_DATA]}),
        # A file that is not JSON: its place cannot be read.
        ("{", {"not_applicable": [NO_DATA]}),
    ],
)
def test_a_unit_whose_place_is_not_in_the_outline_does_not_block_it(repo, auth, cli, text, outline):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text(text)
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert code == 0, reply


def test_revise_writes_the_outline_under_the_record_folders_lock(repo, auth, cli, monkeypatch):
    folder = repo / "blueprint" / "auth"
    seen: list[bool] = []
    write = store.write_outline

    def probed(at: Path, outline: Outline) -> None:
        seen.append(lock_is_held(folder))
        write(at, outline)

    monkeypatch.setattr(store, "write_outline", probed)
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert code == 0, reply
    assert seen == [True]


INTERFACE = {"topic": "interface", "reason": "No caller."}
FAILURE = {"topic": "interface", "section": "failure", "reason": "Nothing fails."}


@pytest.mark.parametrize(
    ("old", "place", "new", "held"),
    [
        # Narrowed: the unit was under the topic's mark already.
        (INTERFACE, {"topic": "interface", "section": "failure"}, FAILURE, False),
        # Widened from the section it sits in.
        (FAILURE, {"topic": "interface", "section": "failure"}, INTERFACE, False),
        # Widened over a unit the section mark did not cover.
        (FAILURE, {"topic": "interface"}, INTERFACE, True),
    ],
)
def test_a_changed_mark_is_held_only_to_the_units_it_newly_covers(repo, auth, cli, old, place, new, held):
    cli("outline", "revise", "auth", stdin={"not_applicable": [old]})
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", **place)
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [new]})
    assert (code, reply.get("error")) == ((1, "conflict") if held else (0, None)), reply


def test_revise_repairs_a_damaged_outline_while_units_are_damaged(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", title="x" * 100)
    unit_file(repo, "D002").write_text("{")
    outline_file(repo).write_text("{")
    code, reply = cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    assert (code, set(reply)) == (0, {"status", "outline", "folder", "next"})
    assert json.loads(outline_file(repo).read_text())["declared_sections"] == [RETRIES]
