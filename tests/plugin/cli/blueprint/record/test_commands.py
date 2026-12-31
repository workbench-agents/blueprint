import json
import os
import shlex
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from blueprint.record import removal
from blueprint.shared import repo as repository
from blueprint.tree import store as tree
from blueprint.unit.model import UNIT_NUMBER_SHAPE
from tests.plugin.cli.blueprint.support import (
    AUTH,
    LINKED_LINKS,
    SYSTEM,
    UNIT,
    add_unit,
    code_fingerprint,
    commit_all,
    edit_record,
    links_file,
    lock_is_held,
    outline_file,
    record_file,
    refused_as_damaged,
    run,
    unit_file,
    write_links,
)


def test_a_created_record_is_returned_by_show(repo, cli):
    code, created = cli("tree", "init", stdin=AUTH)
    assert code == 0, created
    expected = AUTH | {"schema_version": 1}
    assert created["record"] == expected
    assert json.loads(record_file(repo).read_text()) == expected

    code, shown = cli("record", "show", "auth")
    assert code == 0
    assert shown["record"] == expected | {
        "state": "planned",
        "unit_states": {"planned": 0, "implemented": 0, "verified": 0},
    }
    assert shown["units"] == {}


def test_a_reply_about_a_record_names_its_folder_in_full(repo, cli):
    folder = str(repo / "blueprint" / "auth")
    _, created = cli("tree", "init", stdin=AUTH)
    _, shown = cli("record", "show", "auth")
    assert created["folder"] == shown["folder"] == folder

    _, again = cli("tree", "init", stdin=AUTH)
    _, no_unit = cli("record", "show", "auth", "--unit", "D001")
    edit_record(repo, status="planned")
    _, malformed = cli("record", "show", "auth")
    for refusal in (again, no_unit, malformed):
        assert folder in refusal["message"]


@pytest.mark.parametrize("name", ["../auth", "Auth", "a/b", ".git", "auth\n", "a" * 41, "a" * 300])
def test_a_name_that_could_leave_the_records_folder_is_refused(repo, cli, name):
    code, reply = cli("record", "show", name)
    assert code == 1
    assert reply["error"] == "invalid_input"


def test_show_returns_all_units_or_only_the_ones_asked_for(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 11, "C": 3, "R": 1})
    for unit in ("D010", "D002", "C002"):
        add_unit(repo, unit)
    (repo / "blueprint" / "auth" / "notes.json").write_text("{}")

    _, whole = cli("record", "show", "auth")
    assert list(whole["units"]) == ["D002", "D010", "C002"]
    assert whole["units"]["D002"] == {
        "id": "D002",
        "title": "unit D002",
        "statement": "A statement.",
        "why": "A reason.",
    }

    code, some = cli("record", "show", "auth", "--unit", "D010", "--unit", "C002")
    assert code == 0
    assert list(some["units"]) == ["D010", "C002"]


def test_asking_for_a_unit_that_is_not_there_names_it_and_the_ones_that_are(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001")
    code, reply = cli("record", "show", "auth", "--unit", "D001", "--unit", "D007")
    assert code == 1
    assert reply["error"] == "not_found"
    assert "D007" in reply["message"]
    assert "D001" in reply["hint"]


def test_every_unit_asked_for_that_is_not_there_is_named_and_every_one_that_is(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    for unit in ("D001", "D002"):
        add_unit(repo, unit)
    code, reply = cli("record", "show", "auth", "--unit", "D007", "--unit", "D001", "--unit", "D008")
    assert (code, reply["error"]) == (1, "not_found")
    assert reply["message"].endswith("has no unit D007, D008.")
    assert reply["hint"] == "Its units: D001, D002."


def test_a_unit_asked_for_twice_is_shown_once(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    for unit in ("D001", "D002"):
        add_unit(repo, unit)
    asked = ("--unit", "D002", "--unit", "D001", "--unit", "D002")
    code, reply = cli("record", "show", "auth", *asked, "--format", "text")
    assert code == 0, reply
    assert (reply["text"].count("unit D002"), reply["text"].count("unit D001")) == (1, 1)


@pytest.mark.parametrize("unit", ["D1", "X001", "../record", "D001.json", "d001", "D0001", "D\u0660\u0660\u0661"])
def test_a_malformed_unit_number_is_refused(repo, cli, unit):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("record", "show", "auth", "--unit", unit)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert reply["hint"] == f"A unit number is {UNIT_NUMBER_SHAPE}."


@pytest.mark.parametrize("flags", [[], ["--format", "json"]])
def test_json_is_the_format_when_none_is_named_and_may_be_named(repo, cli, flags):
    cli("tree", "init", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli("record", "show", "auth", *flags)
    assert code == 0, reply
    assert set(reply) == {"status", "record", "folder", "size", "units", "outline", "missing", "next"}
    assert reply["status"] == "ok"
    assert reply["units"] == {"D001": {"id": "D001"} | UNIT}


def test_the_text_format_replaces_the_units_with_text(repo, cli):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("record", "show", "auth", "--format", "text")
    assert code == 0, reply
    assert set(reply) == {"status", "record", "folder", "size", "text", "next"}
    assert reply["text"] == "auth: Sign-in (planned)\n\nMissing: purpose, scope, interface, interface / failure, data"


FULL_UNIT = "`blueprint record show auth --unit <number>` returns a unit in full."


def test_titles_gives_the_outline_with_numbers_and_titles_and_nothing_else_of_the_units(auth, repo, cli):
    edit_record(repo, next_number={"D": 3, "C": 2, "R": 1})
    add_unit(repo, "D001", topic="purpose")
    add_unit(repo, "D002", topic="flow")
    add_unit(repo, "C001", of="D001")
    whole = cli("record", "show", "auth")[1]
    code, reply = cli("record", "show", "auth", "--titles")
    assert code == 0, reply
    assert reply.pop("titles") == {"C001": "unit C001", "D001": "unit D001", "D002": "unit D002"}
    assert reply.pop("detail") == FULL_UNIT
    # The gaps and the misplaced units are there as without the flag.
    del whole["units"]
    assert reply == whole
    assert reply["missing"]
    assert list(reply["misplaced"]) == ["D002"]


def test_titles_of_the_units_asked_for_are_given_with_the_other_flags(auth, repo, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002")
    code, reply = cli("record", "show", "auth", "--unit", "D002", "--titles", "--citations", "--links")
    assert code == 0, reply
    assert set(reply) == {"status", "record", "folder", "titles", "detail", "citations", "links", "next"}
    assert reply["titles"] == {"D002": "unit D002"}
    assert list(reply["citations"]) == list(reply["links"]) == ["D002"]


def test_titles_as_text_replace_the_units_and_name_the_call_for_one_in_full(auth, cli):
    code, reply = cli("record", "show", "auth", "--titles", "--format", "text")
    assert code == 0, reply
    assert set(reply) == {"status", "record", "folder", "size", "text", "detail", "next"}
    assert reply["detail"] == FULL_UNIT


@pytest.mark.parametrize("shape", ["xml", "JSON", "markdown", ""])
def test_an_unknown_format_is_refused_with_the_list(repo, cli, shape):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("record", "show", "auth", "--format", shape)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "json, text" in reply["hint"]


@pytest.mark.parametrize("shape", ["json", "text"])
def test_only_a_damaged_file_of_the_units_asked_for_stops_show(repo, cli, shape):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001")
    unit_file(repo, "D002").write_text("{}")
    outline_file(repo).write_text("{")
    # Nothing in the reply is computed from D002 or the outline: the unit asked for comes back whole.
    code, reply = cli("record", "show", "auth", "--unit", "D001", "--format", shape)
    assert (code, reply["status"]) == (0, "ok")
    assert set(reply) == {"status", "record", "folder", "units" if shape == "json" else "text", "next"}
    refused_as_damaged(cli("record", "show", "auth", "--unit", "D002", "--format", shape), "blueprint/auth/D002.json")
    refused_as_damaged(
        cli("record", "show", "auth", "--format", shape), "blueprint/auth/outline.json", "blueprint/auth/D002.json"
    )


def test_the_edges_of_a_record_name_are_trimmed(repo, cli):
    code, reply = cli("tree", "init", stdin=AUTH | {"name": "  Sign-in \n"})
    assert code == 0, reply
    assert reply["record"]["name"] == "Sign-in"
    assert json.loads(record_file(repo).read_text())["name"] == "Sign-in"


def test_the_schema_lists_every_type_with_its_description_alone(cli):
    code, reply = cli("record", "schema")
    assert code == 0, reply
    assert list(reply["types"]) == ["system", "skill", "agent", "code", "command"]
    assert all(set(detail) == {"description"} and detail["description"] for detail in reply["types"].values())
    assert reply["detail"].startswith("`blueprint record schema --type <name>` returns a type's topics")


def test_type_adds_the_topics_and_sections_of_the_types_named_only(cli):
    code, reply = cli("record", "schema", "--type", "agent", "--type", "code", "--type", "agent")
    assert code == 0, reply
    assert "detail" not in reply
    detailed = {name for name, detail in reply["types"].items() if "topics" in detail}
    assert detailed == {"agent", "code"}
    interface = reply["types"]["agent"]["topics"]["interface"]
    assert interface["description"]
    assert interface["sections"]["handoff"].startswith("What it leaves when it ends")


def test_with_a_type_named_the_schema_and_the_types_not_named_are_still_there(cli):
    bare = cli("record", "schema")[1]
    named = cli("record", "schema", "--type", "agent")[1]
    assert named["schema"] == bare["schema"]
    assert named["types"] == bare["types"] | {"agent": named["types"]["agent"]}


def test_a_type_has_the_same_description_named_or_not(cli):
    bare = cli("record", "schema")[1]["types"]
    named = cli("record", "schema", *(word for name in bare for word in ("--type", name)))[1]["types"]
    assert {name: detail["description"] for name, detail in bare.items()} == {
        name: detail["description"] for name, detail in named.items()
    }


def test_a_type_named_twice_counts_once_and_no_repository_is_needed(cli, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, reply = cli("record", "schema", "--type", "code", "--type", "code")
    assert (code, reply) == cli("record", "schema", "--type", "code")
    assert code == 0, reply


@pytest.mark.parametrize("name", ["widget", "System", "", "types"])
def test_an_unknown_type_is_refused_with_the_types(cli, name):
    code, reply = cli("record", "schema", "--type", "agent", "--type", name)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert repr(name) in reply["message"]
    for known in ("system:", "skill:", "agent:", "code:", "command:"):
        assert known in reply["hint"]


def test_every_unknown_type_is_named_in_one_refusal(cli):
    code, reply = cli("record", "schema", "--type", "widget", "--type", "code", "--type", "gadget")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert reply["message"] == "Not a type: 'widget', 'gadget'."


@pytest.mark.parametrize("types", [["command"], ["code", "command"]])
def test_a_record_of_a_command_is_created_alone_or_beside_another_type(repo, cli, types):
    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH | {"types": types})
    assert code == 0, reply
    assert reply["record"]["types"] == types
    assert json.loads((Path(reply["folder"]) / "record.json").read_text())["types"] == types


def test_a_record_of_a_type_the_cli_does_not_know_is_not_created(repo, cli):
    code, reply = cli("tree", "init", stdin=AUTH | {"types": ["code", "widget"]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "types.1:" in reply["message"]
    for known in ("'system'", "'skill'", "'agent'", "'code'", "'command'"):
        assert known in reply["message"]
    assert not record_file(repo).exists()


@pytest.mark.parametrize(
    "argv",
    [["record", "schema", "extra"], ["tree", "init", "extra"], ["record", "show", "auth", "extra"]],
)
def test_an_extra_argument_is_refused(repo, cli, argv):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli(*argv, stdin=AUTH)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "Unexpected argument" in reply["message"]


@pytest.mark.parametrize("shape", ["json", "text"])
def test_with_unit_no_file_but_those_of_the_units_asked_for_is_read(repo, cli, shape):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002")
    # Neither can be read at all: a call that read them would be refused as environment.
    unit_file(repo, "D002").chmod(0)
    outline_file(repo).mkdir()
    code, reply = cli("record", "show", "auth", "--unit", "D001", "--format", shape)
    assert (code, reply["status"]) == (0, "ok")
    code, reply = cli("record", "show", "auth", "--format", shape)
    assert (code, reply["error"]) == (1, "environment")


@pytest.fixture
def two_records(repo, cli) -> Path:
    # A system with two records beneath it, committed: auth, and billing, which refers to nothing yet.
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    cli("record", "create", "--under", "blueprint", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    cli("unit", "create", "billing", "--kind", "D", stdin=UNIT)
    commit_all(repo)
    return repo / "blueprint" / "blueprint"


def test_show_with_citations_returns_what_each_unit_cites_and_what_cites_it(two_records, repo, cli):
    edit = {"title": "Bill", "statement": "Signs in as [[auth:D001]] says.", "why": "Unlike [[D001]]."}
    cli("unit", "create", "billing", "--kind", "C", stdin=UNIT | edit)
    code, reply = cli("record", "show", "auth", "--citations")
    assert code == 0, reply
    assert reply["citations"] == {"D001": {"cites": [], "cited_by": ["billing:C001"]}}

    code, reply = cli("record", "show", "billing", "--unit", "C001", "--citations", "--format", "text")
    assert code == 0, reply
    assert reply["citations"] == {"C001": {"cites": ["auth:D001", "billing:D001"], "cited_by": []}}
    assert "citations" not in cli("record", "show", "billing")[1]


def test_show_of_several_units_with_citations_names_every_unit_that_cites_each(two_records, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Hash", "why": "As [[D001]] says."})
    for title in ("Bill", "Send"):
        why = "As [[auth:D001]] and [[auth:D002]] say."
        assert cli("unit", "create", "billing", "--kind", "C", stdin=UNIT | {"title": title, "why": why})[0] == 0
    code, reply = cli("record", "show", "auth", "--unit", "D001", "--unit", "D002", "--citations")
    assert code == 0, reply
    assert reply["citations"] == {
        "D001": {"cites": [], "cited_by": ["auth:D002", "billing:C001", "billing:C002"]},
        "D002": {"cites": ["auth:D001"], "cited_by": ["billing:C001", "billing:C002"]},
    }


def test_what_a_damaged_unit_of_another_record_cites_still_counts(two_records, repo, cli):
    path = repo / "blueprint" / "blueprint" / "billing" / "D001.json"
    path.write_text(json.dumps({"id": "D001", "statement": "As [[auth:D001]] says."}))
    refused_as_damaged(
        cli("record", "show", "billing", "--unit", "D001", "--citations"), "blueprint/blueprint/billing/D001.json"
    )
    assert cli("record", "show", "auth", "--citations")[1]["citations"]["D001"]["cited_by"] == ["billing:D001"]


def test_citations_and_links_are_each_returned_only_when_asked_for(two_records, cli):
    for flag, returned in (("--citations", {"citations"}), ("--links", {"links"})):
        assert cli("record", "show", "auth", flag)[1].keys() & {"citations", "links"} == returned


LOGIN = "def login(user):\n    return check(user)\n"
CHECK = "def check(user):\n    return True\n"
TEST = "def test_login():\n    assert login('ann')\n"
LINKED = {
    "state": "implemented",
    "wording": "c" * 16,
    "anchors": [
        {"file": "src/login.py", "lines": 2, "fingerprint": code_fingerprint(CHECK)},
        {"file": "src/login.py", "lines": 2, "name": "login", "fingerprint": code_fingerprint(LOGIN)},
    ],
    "proofs": [
        {"file": "tests/test_login.py", "lines": 2, "name": "test_login", "fingerprint": code_fingerprint(TEST)}
    ],
    "references": {"auth:D002": "d" * 16},
}
SHOWN = {
    "state": "implemented",
    "anchors": [
        {"file": "src/login.py", "start": 1, "end": 2, "name": "login"},
        {"file": "src/login.py", "start": 6, "end": 7},
    ],
    "proofs": [{"file": "tests/test_login.py", "start": 1, "end": 2, "name": "test_login"}],
}


def write_code(repo: Path) -> None:
    # What LINKED names, at the lines SHOWN says.
    (repo / "src").mkdir()
    (repo / "src" / "login.py").write_text(f"{LOGIN}\n\n\n{CHECK}")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_login.py").write_text(TEST)


PLANNED_SHOWN = {"state": "planned", "anchors": [], "proofs": []}


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth, a component: D001 linked to code and a test, D002 planned, and R001, which no code implements.
    cli("tree", "init", stdin=AUTH)
    add_unit(repo, "D001", id="D001", statement="As [[D002]] says.")
    add_unit(repo, "D002")
    add_unit(repo, "R001")
    write_links(repo, "D001", json.dumps(LINKED))
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 2})
    write_code(repo)
    return repo


def test_show_with_links_returns_the_state_code_and_tests_of_each_unit_that_has_links(linked, cli):
    code, reply = cli("record", "show", "auth", "--links")
    assert (code, reply["status"]) == (0, "ok"), reply
    assert reply["links"] == {"D001": SHOWN, "D002": PLANNED_SHOWN}
    assert set(reply["units"]) == {"D001", "D002", "R001"}

    assert "links" not in cli("record", "show", "auth")[1]


def test_show_with_links_and_unit_returns_the_links_of_the_units_asked_for(linked, cli):
    code, reply = cli("record", "show", "auth", "--unit", "D001", "--links", "--format", "text")
    assert code == 0, reply
    assert reply["links"] == {"D001": SHOWN}
    assert "text" in reply

    assert cli("record", "show", "auth", "--unit", "R001", "--links")[1]["links"] == {}


@pytest.mark.parametrize("flags", [[], ["--format", "text"], ["--unit", "D001"]])
def test_show_changes_no_file(linked, cli, flags):
    (linked / "src" / "login.py").write_text(f"import os\n{CHECK}{LOGIN}")
    before = {path: path.read_bytes() for path in linked.rglob("*") if path.is_file()}
    assert cli("record", "show", "auth", "--citations", "--links", *flags)[0] == 0
    assert {path: path.read_bytes() for path in linked.rglob("*") if path.is_file()} == before


def test_show_with_links_tells_a_verified_unit_from_an_implemented_one(linked, cli):
    write_links(linked, "D001", json.dumps(LINKED | {"state": "verified"}))
    assert cli("record", "show", "auth", "--links")[1]["links"]["D001"] == SHOWN | {"state": "verified"}


def test_the_places_show_with_links_returns_are_taken_by_unit_link_as_they_are(linked, cli):
    commit_all(linked)
    shown = cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"]

    code, reply = cli("unit", "link", "auth", "--unit", "D001", stdin={k: shown[k] for k in ("anchors", "proofs")})
    assert code == 0, reply
    assert cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"] == shown


def test_the_places_show_with_links_returns_are_at_the_lines_their_code_is_at_now(linked, cli):
    (linked / "src" / "login.py").write_text(f"import os\n{CHECK}{LOGIN}")
    anchors = cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"]["anchors"]
    assert anchors == [
        {"file": "src/login.py", "start": 2, "end": 3},
        {"file": "src/login.py", "start": 4, "end": 5, "name": "login"},
    ]


def test_a_place_whose_file_does_not_hold_its_lines_is_shown_with_none(linked, cli):
    (linked / "src" / "login.py").write_text(CHECK)
    (linked / "tests" / "test_login.py").unlink()
    shown = cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"]
    assert shown["anchors"] == [
        {"file": "src/login.py", "start": None, "end": None, "name": "login"},
        {"file": "src/login.py", "start": 1, "end": 2},
    ]
    assert shown["proofs"] == [{"file": "tests/test_login.py", "start": None, "end": None, "name": "test_login"}]


def test_a_unit_with_no_links_file_is_shown_as_planned(linked, cli):
    assert not links_file(linked, "D002").exists()
    code, reply = cli("record", "show", "auth", "--links")
    assert (code, reply["status"]) == (0, "ok"), reply
    assert reply["links"]["D002"] == PLANNED_SHOWN


def test_a_damaged_links_file_stops_show_of_the_record_and_of_its_unit_with_links(linked, cli):
    write_links(linked, "D002", json.dumps(LINKED | {"state": "planned", "wording": None, "anchors": [], "proofs": []}))
    file = "blueprint/auth/.links/D002.links.json"
    # The record's state is computed from the links files, so it is stopped without --links too.
    for args in ((), ("--links",), ("--unit", "D002", "--links")):
        refused_as_damaged(cli("record", "show", "auth", *args), file)
    [problem] = [issue["problem"] for issue in cli("record", "validate", "auth")[1]["issues"] if "damaged" in issue]
    assert "a planned unit has no links file" in problem

    # With --unit only --links reads the links files, and only those of the units asked for.
    assert cli("record", "show", "auth", "--unit", "D002")[0] == 0
    assert cli("record", "show", "auth", "--unit", "D001", "--links")[0] == 0


def test_every_damaged_links_file_of_a_record_is_named_and_returned(linked, cli):
    for number in ("D001", "D002"):
        write_links(linked, number, "{")
    files = [f".links/{number}.links.json" for number in ("D001", "D002")]
    refused_as_damaged(cli("record", "show", "auth"), *(f"blueprint/auth/{file}" for file in files))
    issues = cli("record", "validate", "auth")[1]["issues"]
    assert [issue["file"] for issue in issues if "damaged" in issue] == files


def test_show_names_the_damaged_files_it_needs_in_the_order_they_are_repaired_in(two_records, repo, cli):
    for title in ("First", "Second"):
        cli("unit", "create", "blueprint", "--kind", "D", stdin=UNIT | {"title": title})
    unit_file(repo, "D001", "blueprint").write_text("{")
    write_links(repo, "D002", "{", "blueprint")
    outline_file(repo, "blueprint").write_text("{")
    write_links(repo, "D001", "{", "blueprint/auth")
    # The state of the system is read from the links files beneath it, and from no unit there.
    unit_file(repo, "D001", "blueprint/billing").write_text("{")
    own = ("blueprint/blueprint/D001.json", "blueprint/blueprint/.links/D002.links.json")
    refused_as_damaged(
        cli("record", "show", "blueprint"),
        "blueprint/blueprint/outline.json",
        *own,
        "blueprint/blueprint/auth/.links/D001.links.json",
    )
    refused_as_damaged(cli("record", "show", "blueprint", "--unit", "D001", "--unit", "D002", "--links"), *own)


def test_a_system_shows_the_links_of_the_units_that_have_them(two_records, repo, cli):
    for title in ("One", "Two"):
        sent = UNIT | {"topic": "purpose", "title": title}
        assert cli("unit", "create", "blueprint", "--kind", "D", stdin=sent)[0] == 0
    code, reply = cli("record", "show", "blueprint", "--links")
    assert code == 0, reply
    assert (set(reply["units"]), reply["links"]) == ({"D001", "D002"}, {})
    folder = repo / "blueprint" / "blueprint" / ".links"
    folder.mkdir()
    (folder / "D001.links.json").write_text(json.dumps(LINKED))
    write_code(repo)
    assert cli("record", "show", "blueprint", "--links")[1]["links"] == {"D001": SHOWN}
    (folder / "D002.links.json").write_text("{}")
    refused_as_damaged(cli("record", "show", "blueprint", "--links"), "blueprint/blueprint/.links/D002.links.json")


def test_remove_deletes_the_records_folder_and_a_repeat_finds_nothing(two_records, repo, cli):
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply
    assert reply["removed"] == "auth"
    assert reply["folder"] == str(two_records / "auth")
    assert not (two_records / "auth").exists()
    assert (two_records / "billing" / "D001.json").is_file()
    assert [path.name for path in (repo / "blueprint").iterdir()] == ["blueprint"]

    code, again = cli("record", "remove", "auth")
    assert code == 1
    assert again["error"] == "not_found"
    _, valid = cli("record", "validate")
    assert valid["valid"], valid


@pytest.mark.parametrize("where", ["D001.json", ".links/D001.links.json"])
def test_remove_refuses_a_record_another_record_refers_to(two_records, cli, where):
    path = two_records / "billing" / where
    if where.startswith(".links"):
        path.parent.mkdir()
        data = LINKED_LINKS | {"references": {"auth:D001": "0" * 16}}
    else:
        data = json.loads(path.read_text())
        data["statement"] = "Billing signs in as [[auth:D001]] says; [[authors:D002]] is another record."
    path.write_text(json.dumps(data))

    code, reply = cli("record", "remove", "auth")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert f"billing/{where} names auth:D001" in reply["message"]
    assert "authors" not in reply["message"]
    assert ("blueprint unit link" in reply["hint"]) == where.startswith(".links")
    assert (two_records / "auth").is_dir()


def test_every_unit_and_links_file_of_every_other_record_is_searched_for_references(two_records, repo, cli):
    cli("record", "create", "--under", "blueprint", stdin=AUTH | {"name": "Payments", "short_name": "payments"})
    folder = two_records / "payments"
    cli("unit", "create", "payments", "--kind", "D", stdin=UNIT)
    citing = {"title": "Sign in to pay", "statement": "Signs in as [[auth:D001]] says."}
    cli("unit", "create", "payments", "--kind", "D", stdin=UNIT | citing)
    cli("unit", "create", "billing", "--kind", "D", stdin=UNIT | citing)
    (folder / ".links").mkdir()
    for number, cited in (("D001", {}), ("D002", {"auth:D001": "0" * 16})):
        links = LINKED_LINKS | {"references": cited}
        (folder / ".links" / f"{number}.links.json").write_text(json.dumps(links))
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "billing/D002.json names auth:D001" in reply["message"]
    assert "payments/D002.json names auth:D001" in reply["message"]
    assert "payments/.links/D002.links.json names auth:D001" in reply["message"]
    assert "once that unit no longer cites them, `blueprint unit link" in reply["hint"]


def test_a_unit_file_a_merge_left_in_conflict_still_stops_the_removal_of_what_it_cites(two_records, cli):
    path = two_records / "billing" / "D001.json"
    path.write_text(path.read_text().replace(UNIT["why"], "<<<<<<< HEAD\nAs [[auth:D001]] says.\n======="))
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now"), reply
    assert "billing/D001.json names auth:D001" in reply["message"]


def test_a_record_whose_own_units_cite_each_other_is_removed(two_records, repo, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Reset", "why": "As [[D001]] says."})
    commit_all(repo)
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply


def test_the_lesson_of_a_replaced_record_goes_in_a_rejected_approach_of_its_replacement(two_records, cli):
    citing = UNIT | {"statement": "Billing signs in as [[auth:D001]] says."}
    cli("unit", "revise", "billing", "--unit", "D001", stdin=citing)
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "the lesson goes in a rejected approach of the record that replaces it" in reply["hint"]


def test_a_record_has_no_field_for_a_record_it_came_from(two_records, cli):
    _, reply = cli("record", "schema")
    assert set(reply["schema"]["properties"]) == {"name", "short_name", "types"}
    replacing = AUTH | {"short_name": "sign-in", "replaces": "auth"}
    code, refused = cli("record", "create", "--under", "blueprint", stdin=replacing)
    assert (code, refused["error"]) == (1, "invalid_input")
    assert "replaces" in refused["message"]


def test_remove_refuses_a_record_that_holds_another(two_records, cli):
    cli("record", "create", "--under", "blueprint", stdin=SYSTEM | {"short_name": "lifecycle"})
    cli("record", "create", "--under", "lifecycle", stdin=AUTH | {"short_name": "design"})
    commit_all(two_records.parents[1])

    code, holds = cli("record", "remove", "lifecycle")
    assert code == 1
    assert holds["error"] == "not_allowed_now"
    assert "holds other records: design" in holds["message"]
    assert (two_records / "lifecycle" / "design").is_dir()

    assert cli("record", "remove", "design")[0] == 0
    assert cli("record", "remove", "lifecycle")[0] == 0


def test_remove_names_every_record_inside_the_one_it_refuses(two_records, cli):
    cli("record", "create", "--under", "blueprint", stdin=SYSTEM | {"short_name": "lifecycle"})
    for inside in ("design", "judge"):
        cli("record", "create", "--under", "lifecycle", stdin=AUTH | {"short_name": inside})
    code, holds = cli("record", "remove", "lifecycle")
    assert (code, holds["error"]) == (1, "not_allowed_now")
    assert "holds other records: design, judge." in holds["message"]


def test_a_lone_record_that_is_not_directly_in_the_records_folder_is_no_top_and_is_removed(repo, cli):
    folder = repo / "blueprint" / "stray" / "auth"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps(AUTH | {"schema_version": 1}))
    commit_all(repo)
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply
    assert not folder.exists()


@pytest.mark.parametrize("words", [["tree", "init"], ["record", "create", "--under", "blueprint"]])
def test_a_record_is_created_under_the_lock_of_the_repository(repo, cli, monkeypatch, words):
    if words[0] == "record":
        cli("tree", "init", stdin=SYSTEM)
    held = []
    write = repository.write_json

    def probed(path: Path, data: object) -> None:
        held.append(lock_is_held(repo))
        write(path, data)

    monkeypatch.setattr("blueprint.shared.repo.write_json", probed)
    code, reply = cli(*words, stdin=AUTH | {"short_name": "billing"})
    assert code == 0, reply
    assert held == [True]


def test_remove_refuses_the_top_record_but_not_one_misplaced_beside_it(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    commit_all(repo)
    code, top = cli("record", "remove", "blueprint")
    assert code == 1
    assert top["error"] == "not_allowed_now"
    assert "top record" in top["message"]
    assert (repo / "blueprint" / "blueprint").is_dir()

    (repo / "blueprint" / "auth").mkdir()
    record_file(repo).write_text(json.dumps(AUTH | {"schema_version": 1}))
    commit_all(repo)
    code, beside = cli("record", "remove", "auth")
    assert code == 0, beside


@pytest.mark.parametrize("change", ["untracked", "modified"])
def test_remove_refuses_a_record_with_files_git_does_not_hold(two_records, cli, change):
    folder = two_records / "auth"
    if change == "untracked":
        (folder / "notes.md").write_text("a draft")
    else:
        (folder / "D001.json").write_text("{}")
    code, reply = cli("record", "remove", "auth")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert ("notes.md" if change == "untracked" else "D001.json") in reply["message"]
    assert (folder / "record.json").is_file()


def test_a_file_git_does_not_hold_in_another_record_does_not_stop_the_removal(two_records, cli):
    (two_records / "billing" / "notes.md").write_text("a draft")
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply
    assert (two_records / "billing" / "notes.md").read_text() == "a draft"


def test_remove_outside_a_working_git_repository_is_refused(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    code, reply = cli("record", "remove", "auth")
    assert code == 1
    assert reply["error"] == "environment"
    assert (repo / "blueprint" / "blueprint" / "auth").is_dir()


def test_remove_refuses_a_record_that_holds_a_file_git_ignores(two_records, repo, cli):
    # git cannot bring such a file back. Only the .DS_Store macOS leaves does not count.
    (repo / ".gitignore").write_text(".notes\nscratch/\n.DS_Store\n")
    commit_all(repo)
    folder = two_records / "auth"
    (folder / ".DS_Store").write_text("")
    (folder / ".notes").write_text("mine")
    (folder / "scratch").mkdir()
    (folder / "scratch" / "draft.md").write_text("mine")
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/.notes" in reply["message"]
    assert "auth/scratch/draft.md" in reply["message"]
    assert ".DS_Store" not in reply["message"]
    assert "moves it elsewhere" in reply["hint"]
    assert (folder / ".notes").read_text() == "mine"

    (folder / ".notes").unlink()
    (folder / "scratch" / "draft.md").unlink()
    assert cli("record", "remove", "auth")[0] == 0


def test_a_file_whose_deletion_is_staged_does_not_stop_the_removal(two_records, cli):
    subprocess.run(["git", "rm", "-q", "D001.json"], cwd=two_records / "auth", check=True)
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply


@pytest.mark.parametrize("file", ["notes.md", "D001.json"])
def test_remove_refuses_a_file_that_is_staged_and_then_deleted(two_records, cli, file):
    # Only the index has what was staged.
    (two_records / "auth" / file).write_text("mine")
    subprocess.run(["git", "add", file], cwd=two_records / "auth", check=True)
    (two_records / "auth" / file).unlink()
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert f"auth/{file}" in reply["message"]


def test_remove_refuses_a_record_with_a_new_file_that_is_staged_or_a_ds_store_git_does_not_ignore(two_records, cli):
    folder = two_records / "auth"
    (folder / "notes.md").write_text("mine")
    subprocess.run(["git", "add", "notes.md"], cwd=folder, check=True)
    (folder / ".DS_Store").write_text("")
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/notes.md" in reply["message"]
    assert "auth/.DS_Store" in reply["message"]


def test_every_step_of_a_removal_runs_under_its_locks(two_records, repo, cli, monkeypatch):
    held = {}

    def probe(module: ModuleType, name: str) -> None:
        called = getattr(module, name)

        def probed(*args: object) -> object:
            held.setdefault(name, set()).add((lock_is_held(repo), lock_is_held(two_records / "auth")))
            return called(*args)

        monkeypatch.setattr(module, name, probed)

    probe(tree, "records_under")
    probe(removal, "references_to")
    probe(repository, "uncommitted")
    probe(repository, "discard")
    code, reply = cli("record", "remove", "auth")
    assert code == 0, reply
    # The repository's lock is held throughout, the record's own for what git holds of it and for the deletion.
    assert set(held) == {"records_under", "references_to", "uncommitted", "discard"}
    assert all(root for seen in held.values() for root, _ in seen)
    assert held["uncommitted"] == held["discard"] == {(True, True)}


def test_a_removal_that_fails_halfway_is_refused_with_the_command_that_brings_the_files_back(
    two_records, repo, cli, monkeypatch
):
    unlink = os.unlink

    def one_file_stays(path: str, *, dir_fd: int | None = None) -> None:
        if str(path).endswith("record.json"):
            raise PermissionError(1, "Operation not permitted", path)
        unlink(path, dir_fd=dir_fd)

    folder = two_records / "auth"
    before = {path: path.read_bytes() for path in folder.rglob("*.json")}
    with monkeypatch.context() as patched:
        patched.setattr(os, "unlink", one_file_stays)
        code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "environment")
    (folder / "D001.json").unlink(missing_ok=True)
    restore = reply["hint"].partition("`")[2].partition("`")[0]
    subprocess.run(shlex.split(restore), cwd=repo, check=True)
    assert {path: path.read_bytes() for path in folder.rglob("*.json")} == before


def test_remove_reads_no_standard_input(two_records, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", None)
    code, reply = run(capsys, "record", "remove", "auth")
    assert code == 0, reply


def test_remove_takes_one_record_and_nothing_else(repo, cli):
    code, missing = cli("record", "remove")
    assert code == 1
    assert missing["error"] == "invalid_input"
    code, extra = cli("record", "remove", "auth", "billing")
    assert code == 1
    assert extra["error"] == "invalid_input"
