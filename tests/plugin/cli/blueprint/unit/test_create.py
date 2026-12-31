import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from blueprint.shared import repo as repo_module
from blueprint.unit.model import Kind
from tests.plugin.cli.blueprint.links.support import git
from tests.plugin.cli.blueprint.support import (
    CLI,
    NO_DATA,
    RETRIES,
    UNIT,
    add_unit,
    commit_all,
    counter_file,
    edit_record,
    outline_file,
    parse_reply,
    record_file,
    refused_as_damaged,
    unit_file,
)
from tests.plugin.cli.blueprint.unit.support import counters, titled


def test_a_created_unit_is_returned_with_its_id_and_the_records_folder(auth, cli):
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert code == 0, reply
    assert reply["unit"] == {"id": "D001"} | UNIT
    assert reply["folder"] == str(auth)

    _, shown = cli("record", "show", "auth")
    assert shown["units"] == {"D001": reply["unit"]}


def test_two_units_of_one_kind_get_different_numbers_and_each_kind_counts_alone(repo, auth, cli):
    made = [("D", "one"), ("D", "two"), ("C", "three"), ("R", "four"), ("D", "five")]
    ids = [cli("unit", "create", "auth", "--kind", kind, stdin=titled(title))[1]["unit"]["id"] for kind, title in made]
    assert ids == ["D001", "D002", "C001", "R001", "D003"]
    assert counters(repo) == {"D": 4, "C": 2, "R": 2}


@pytest.mark.parametrize("kinds", ["DC", "DR", "CR"])
def test_branches_that_add_units_of_different_kinds_merge_without_a_conflict(repo, auth, cli, kinds):
    for kind in "DCR":
        cli("unit", "create", "auth", "--kind", kind, stdin=titled(kind, of=None if kind == "D" else "D001"))
    commit_all(repo)
    for kind in kinds:
        git(repo, "checkout", "-q", "-b", kind, "HEAD" if kind == kinds[0] else f"{kinds[0]}~1")
        code, reply = cli("unit", "create", "auth", "--kind", kind, stdin=titled(f"new {kind}", of="D001"))
        assert code == 0, reply
        commit_all(repo)
    git(repo, "merge", "-q", "-m", "both", kinds[0])
    code, shown = cli("record", "show", "auth")
    assert code == 0, shown
    assert {f"{kind}002" for kind in kinds} <= shown["units"].keys()
    assert counters(repo) == {kind: 3 if kind in kinds else 2 for kind in "DCR"}


def test_a_unit_writes_the_counter_of_its_kind_alone(repo, auth, cli):
    before = record_file(repo).read_bytes()
    cli("unit", "create", "auth", "--kind", "C", stdin=UNIT)
    assert json.loads(counter_file(repo, "C").read_text()) == {"next_number": 2}
    assert not counter_file(repo, "D").exists()
    assert record_file(repo).read_bytes() == before


def test_the_number_of_a_deleted_unit_is_not_handed_out_again(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("two"))
    (auth / "D002.json").unlink()
    _, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("two"))
    assert reply["unit"]["id"] == "D003"


@pytest.mark.parametrize(
    "unit",
    [titled("one", why="Another reason."), titled("x" * 89), titled("new", of="D007"), titled("new", of="D1")],
)
def test_a_refused_create_writes_nothing_and_uses_up_no_number(repo, auth, cli, unit):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    before = counters(repo)
    code, _ = cli("unit", "create", "auth", "--kind", "D", stdin=unit)
    assert code == 1
    assert counters(repo) == before
    assert sorted(path.name for path in auth.iterdir()) == ["D001.json", "next-D.json", "record.json"]
    _, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("two"))
    assert reply["unit"]["id"] == "D002"


def test_a_repeated_create_returns_the_unit_and_writes_nothing(repo, auth, cli):
    _, first = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "purpose"})
    before = {path: path.read_bytes() for path in auth.rglob("*") if path.is_file()}
    code, second = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "purpose"})
    assert code == 0, second
    assert second == first
    assert {path: path.read_bytes() for path in auth.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize(
    ("place", "other"),
    [
        ({"topic": "data"}, {"topic": "purpose"}),
        ({"topic": "interface", "section": "failure"}, {"topic": "interface"}),
        ({}, {"of": "D001"}),
    ],
)
def test_any_unit_can_be_repeated_and_one_placed_elsewhere_is_a_conflict(auth, cli, place, other):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    _, second = cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", **place))
    assert cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", **place)) == (0, second)
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("two", **other))
    assert (code, reply["error"]) == (1, "conflict")
    assert "D002" in reply["message"]


def test_a_unit_of_another_kind_with_the_same_fields_is_no_repeat(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=UNIT)
    assert (code, reply["unit"]["id"]) == (0, "C001")


def test_the_same_title_with_another_text_is_a_conflict_that_names_the_unit(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"statement": "Another statement."})
    assert code == 1
    assert reply["error"] == "conflict"
    assert "D001" in reply["message"]
    assert str(auth) in reply["message"]
    assert "unit revise auth --unit D001" in reply["hint"]
    assert not unit_file(repo, "D002").exists()


def test_another_unit_with_the_same_title_is_a_conflict_even_if_the_rest_differs(auth, cli):
    cli("unit", "create", "auth", "--kind", "C", stdin=UNIT)
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"why": "Another reason."})
    assert (code, reply["error"]) == (1, "conflict")
    assert "C001" in reply["message"]


def test_units_of_different_kinds_may_share_a_title(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("unit", "create", "auth", "--kind", "R", stdin=UNIT)
    assert code == 0, reply


@pytest.mark.parametrize("flags", [[], ["--kind", "X"], ["--kind", "d"], ["--kind", "decision"], ["--kind", ""]])
def test_a_missing_or_unknown_kind_is_refused_with_the_three_letters_and_their_meaning(auth, cli, flags):
    code, reply = cli("unit", "create", "auth", *flags, stdin=UNIT)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert Kind.described() in reply["hint"]


def test_the_refusal_of_a_kind_says_what_each_letter_stands_for(auth, cli):
    _, reply = cli("unit", "create", "auth", stdin=UNIT)
    for told in ("D: A decision", "C: A constraint", "R: A rejected approach"):
        assert told in reply["hint"]


def test_of_names_a_unit_that_is_in_the_record(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=titled("one"))
    code, reply = cli("unit", "create", "auth", "--kind", "R", stdin=titled("two", of="D002"))
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert f"of: {auth} has no unit D002" in reply["message"]
    assert "D001" in reply["hint"]

    code, reply = cli("unit", "create", "auth", "--kind", "R", stdin=titled("two", of="D001"))
    assert code == 0, reply
    assert reply["unit"]["of"] == "D001"


def test_create_waits_until_the_damaged_units_and_outline_are_repaired(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    unit_file(repo, "D001").write_text("{")
    refused_as_damaged(cli("unit", "create", "auth", "--kind", "D", stdin=titled("other")), "blueprint/auth/D001.json")
    # The outline is named first, as it is repaired first.
    outline_file(repo).write_text("{")
    refused_as_damaged(
        cli("unit", "create", "auth", "--kind", "D", stdin=titled("other")),
        "blueprint/auth/outline.json",
        "blueprint/auth/D001.json",
    )
    assert not unit_file(repo, "D002").exists()


def test_a_unit_may_belong_to_a_damaged_one(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", why="")
    add_unit(repo, "D002")
    code, reply = cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("new", of="D001"))
    assert code == 0, reply


def test_a_save_that_fails_hands_out_nothing(repo, auth, cli, monkeypatch):
    def fail(path: Path, data: object) -> None:
        raise OSError(13, "Permission denied", str(path))

    with monkeypatch.context() as patch:
        patch.setattr(repo_module, "write_json", fail)
        code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert (code, reply["error"]) == (1, "environment")
    _, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert reply["unit"]["id"] == "D001"


def test_a_unit_whose_file_cannot_be_written_never_shares_its_number(repo, auth, cli, monkeypatch):
    write = repo_module.write_json

    def fail_for_units(path: Path, data: object) -> None:
        if path.name != "next-D.json":
            raise OSError(13, "Permission denied", str(path))
        write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(repo_module, "write_json", fail_for_units)
        code, _ = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert code == 1
    _, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert reply["unit"]["id"] == "D002"


def test_a_unit_whose_write_stops_halfway_is_not_there(repo, auth, cli, monkeypatch):
    write = Path.write_bytes

    def disk_full(path: Path, data: bytes) -> int:
        if "D001" in path.name:
            write(path, data[:10])
            raise OSError(28, "No space left on device")
        return write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", disk_full)
        code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert (code, reply["error"]) == (1, "environment")
    assert not list(auth.rglob("*D001*"))


CREATE_FIVE = """
import io, json, sys
from blueprint.cli.main import main
for n in range(5):
    sys.stdin = io.StringIO(json.dumps({"title": f"{sys.argv[1]}-{n}", "statement": "s", "why": "w"}))
    main(["unit", "create", "auth", "--kind", "D"])
"""


def test_processes_creating_units_at_once_get_different_numbers(repo, auth):
    env = os.environ | {"PYTHONPATH": str(CLI)}
    running = [
        subprocess.Popen(
            [sys.executable, "-c", CREATE_FIVE, str(p)], cwd=repo, env=env, stdout=subprocess.PIPE, text=True
        )
        for p in range(6)
    ]
    out = [process.communicate()[0] for process in running]
    replies = [parse_reply(line) for text in out for line in text.splitlines(keepends=True)]
    assert all(reply["status"] == "ok" for reply in replies), replies
    assert sorted(reply["unit"]["id"] for reply in replies) == [f"D{n:03}" for n in range(1, 31)]
    assert counters(repo)["D"] == 31


def test_hand_added_units_count_for_of_and_titles(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001")
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("unit D001"))
    assert (code, reply["error"]) == (1, "conflict")
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=titled("new", of="D001"))
    assert code == 0, reply


def test_the_edges_of_a_text_are_trimmed_before_it_is_counted_compared_and_stored(repo, auth, cli):
    padded = {"title": "  Use passwords \n", "statement": "\tA statement.  ", "why": " " * 40 + "y" * 330 + " " * 40}
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=padded)
    assert code == 0, reply
    assert reply["unit"] == {"id": "D001", "title": "Use passwords", "statement": "A statement.", "why": "y" * 330}
    assert json.loads(unit_file(repo, "D001").read_text()) == reply["unit"]
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("Use passwords "))
    assert (code, reply["error"]) == (1, "conflict")
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("   "))
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "title:" in reply["message"]


def test_a_unit_is_placed_under_a_topic_and_a_section_and_the_place_is_stored(repo, auth, cli):
    place = {"topic": "interface", "section": "failure"}
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | place)
    assert code == 0, reply
    assert reply["unit"] == {"id": "D001"} | UNIT | place
    assert json.loads(unit_file(repo, "D001").read_text()) == reply["unit"]
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=titled("topic alone", topic="purpose"))
    assert code == 0, reply
    assert "section" not in json.loads(unit_file(repo, "D002").read_text())


def test_a_section_the_record_declares_is_a_place(repo, auth, cli):
    retries = {"topic": "interface", "section": "retries"}
    code, _ = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | retries)
    assert code == 1
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES]})
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | retries)
    assert code == 0, reply
    assert reply["unit"]["section"] == "retries"


@pytest.mark.parametrize(
    ("mark", "place"),
    [
        (NO_DATA, {"topic": "data"}),
        ({"topic": "interface", "reason": "No caller."}, {"topic": "interface", "section": "failure"}),
        (
            {"topic": "interface", "section": "failure", "reason": "Nothing fails."},
            {"topic": "interface", "section": "failure"},
        ),
    ],
)
def test_a_place_marked_not_applicable_takes_no_unit(repo, auth, cli, mark, place):
    cli("outline", "revise", "auth", stdin={"not_applicable": [mark]})
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | place)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "is marked not applicable" in reply["message"]
    marked = f"{mark['topic']} / {mark['section']}" if "section" in mark else mark["topic"]
    allowed = reply["hint"].split("allows: ", 1)[1].split(". ", 1)[0].split(", ")
    assert marked not in allowed
    assert "purpose" in allowed


@pytest.mark.parametrize("section", ["retries", "timeouts"])
def test_each_of_several_declared_sections_is_a_place(repo, auth, cli, section):
    declared = [RETRIES, RETRIES | {"section": "timeouts"}]
    cli("outline", "revise", "auth", stdin={"declared_sections": declared})
    place = {"topic": "interface", "section": section}
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | place)
    assert code == 0, reply


def test_the_places_allowed_leave_out_every_marked_topic_with_its_sections(repo, auth, cli):
    marks = [{"topic": "interface", "reason": "No caller."}, NO_DATA]
    cli("outline", "revise", "auth", stdin={"not_applicable": marks})
    _, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "data"})
    assert "The places auth allows: purpose, scope. " in reply["hint"]


def test_a_unit_moved_away_lets_the_outline_mark_its_old_place(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "data"})
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert (code, reply["error"]) == (1, "conflict")
    assert "unit revise auth --unit" in reply["hint"]
    cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"topic": "purpose"})
    code, reply = cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})
    assert code == 0, reply


def test_a_unit_refused_for_its_place_uses_up_no_number(repo, auth, cli):
    before = counters(repo)
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"topic": "flow"})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert counters(repo) == before


def test_a_new_unit_has_no_links_file_and_is_planned(repo, auth, cli):
    for kind in "DCR":
        cli("unit", "create", "auth", "--kind", kind, stdin=titled(kind))
    assert list(repo.rglob(".links")) == []
    _, reply = cli("record", "validate", "auth")
    assert [issue for issue in reply["issues"] if issue["kind"] == "links"] == []
    _, shown = cli("record", "show", "auth", "--links")
    assert {number: links["state"] for number, links in shown["links"].items()} == {
        "C001": "planned",
        "D001": "planned",
    }


def test_a_link_to_a_unit_of_the_record_or_of_another_is_written_as_it_is(billing, cli):
    statement = "As [[D001]] and [[billing:D001]] say, unlike [[R001]]."
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=titled("Linked", statement=statement))
    assert code == 0, reply
    assert reply["unit"]["statement"] == statement


def test_a_link_in_backticks_is_an_example_that_is_not_checked_and_cites_nothing(three, repo, cli):
    example = titled("Example", statement="A link reads `[[auth:D009]]` or `[[R001]]`.", why="As in `[[x]]`.")
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=example | {"title": "As `[[D001]]` shows"})
    assert code == 0, reply
    commit_all(repo)
    assert cli("record", "show", "auth", "--unit", "C001", "--citations")[1]["citations"]["C001"]["cites"] == []
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0


def test_each_link_between_two_pieces_of_code_is_checked_and_read(three, cli):
    create = ("unit", "create", "auth", "--kind", "C")
    code, reply = cli(*create, stdin=titled("Linked", statement="`x`, as [[D001]] and [[D009]] say, is `y`."))
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "[[D009]] names no unit" in reply["message"]
    assert cli(*create, stdin=titled("Linked", statement="`x`, as [[D001]] and [[R001]] say, is `y`."))[0] == 0
    _, shown = cli("record", "show", "auth", "--unit", "C001", "--citations")
    assert shown["citations"]["C001"]["cites"] == ["auth:D001", "auth:R001"]


def test_a_backtick_in_one_field_never_pairs_with_one_in_another(three, repo, cli):
    split = titled("Split", statement="The ` key opens code. As [[R001]] says.", why="A ` closes it.")
    assert cli("unit", "create", "auth", "--kind", "C", stdin=split)[0] == 0
    commit_all(repo)
    assert cli("record", "show", "auth", "--unit", "C001", "--citations")[1]["citations"]["C001"]["cites"] == [
        "auth:R001"
    ]
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/C001.json names auth:R001" in reply["message"]


def test_a_link_to_a_short_name_two_records_share_is_refused(billing, repo, cli):
    twin = repo / "blueprint" / "auth" / "elsewhere" / "billing"
    twin.mkdir(parents=True)
    (twin / "record.json").write_text("{}")
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=titled("Twin", statement="As [[billing:D001]]."))
    assert code == 1
    assert "2 records are named 'billing'" in reply["message"]
