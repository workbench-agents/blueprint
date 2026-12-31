import json
import shutil
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, UNIT, commit_all

# Each command that takes a record, as it is called on the record named auth.
COMMANDS = {
    "record show": (("record", "show", "auth"), None),
    "record validate": (("record", "validate", "auth"), None),
    "unit create": (("unit", "create", "auth", "--kind", "D"), UNIT | {"title": "Another"}),
    "unit revise": (("unit", "revise", "auth", "--unit", "D001"), UNIT | {"title": "Revised"}),
    "outline revise": (("outline", "revise", "auth"), {}),
    "unit remove": (("unit", "remove", "auth", "--unit", "D001"), None),
    "record remove": (("record", "remove", "auth"), None),
}


@pytest.fixture
def nested(repo, cli) -> Path:
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    # record remove deletes only what git holds.
    commit_all(repo)
    return repo / "blueprint" / "blueprint" / "auth"


@pytest.fixture
def twice(repo, cli) -> list[Path]:
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    copy = repo / "blueprint" / "auth"
    shutil.copytree(repo / "blueprint" / "blueprint" / "auth", copy)
    return [repo / "blueprint" / "blueprint" / "auth", copy]


@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_finds_a_record_nested_in_another_records_folder(nested, cli, command):
    argv, stdin = COMMANDS[command]
    code, reply = cli(*argv, stdin=stdin)
    assert code == 0, reply
    assert reply["status"] == "ok", reply
    if "folder" in reply:
        assert reply["folder"] == str(nested)


def test_validate_without_a_name_checks_a_nested_record(nested, cli):
    (nested / "D001.json").write_text("not json")
    code, reply = cli("record", "validate")
    assert code == 0, reply
    assert reply["checked"] == 2
    assert list(reply["invalid"]) == ["auth"]


def test_the_records_beneath_each_of_several_records_are_found(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    for system, component in (("access", "auth"), ("money", "billing")):
        cli("record", "create", "--under", "blueprint", stdin=SYSTEM | {"short_name": system})
        cli("record", "create", "--under", system, stdin=AUTH | {"short_name": component})
    for system, component in (("access", "auth"), ("money", "billing")):
        code, reply = cli("record", "show", component)
        assert code == 0, reply
        assert reply["folder"] == str(repo / "blueprint" / "blueprint" / system / component)
    assert cli("record", "validate")[1]["checked"] == 5


@pytest.mark.parametrize("command", COMMANDS)
def test_a_name_two_records_hold_refuses_the_command(twice, cli, command):
    argv, stdin = COMMANDS[command]
    code, reply = cli(*argv, stdin=stdin)
    assert code == 1
    assert reply["error"] == "conflict"
    for folder in twice:
        assert str(folder) in reply["message"]
    assert "renamed" in reply["hint"]


def test_validate_without_a_name_sums_the_issues_of_both_records_of_a_duplicated_name(twice, cli):
    record = json.loads((twice[0] / "record.json").read_text())
    (twice[0] / "record.json").write_text(json.dumps(record | {"next_number": {"D": 1, "C": 1, "R": 1}}))
    (twice[1] / "D001.json").write_text("not json")
    code, reply = cli("record", "validate")
    assert code == 0, reply
    assert reply["checked"] == 3
    # The copy is also beside the top record, and the top record beside it.
    assert reply["invalid"] == {
        "auth": {"issues": 5, "kinds": {"counter": 1, "unit_file": 1, "structure": 3}},
        "blueprint": {"issues": 1, "kinds": {"structure": 1}},
    }


def test_create_refuses_a_name_a_nested_record_holds(nested, cli):
    code, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH)
    assert code == 1
    assert reply["error"] == "conflict"
    assert str(nested) in reply["message"]


def test_create_never_writes_over_a_record_file_behind_a_symlinked_folder(repo, cli):
    # The walk skips the link, so only the file at the path says the name is taken.
    cli("tree", "init", stdin=SYSTEM)
    before = (repo / "blueprint" / "blueprint" / "record.json").read_text()
    (repo / "blueprint" / "blueprint" / "auth").symlink_to(repo / "blueprint" / "blueprint", target_is_directory=True)
    code, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH)
    assert code == 1
    assert reply["error"] == "conflict"
    assert (repo / "blueprint" / "blueprint" / "record.json").read_text() == before


def test_create_never_writes_over_a_record_file_whose_folder_differs_in_case(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    upper = repo / "blueprint" / "blueprint" / "Auth"
    (repo / "blueprint" / "blueprint" / "auth").rename(upper)
    if not (repo / "blueprint" / "blueprint" / "auth").exists():
        pytest.skip("this filesystem tells Auth from auth")
    before = (upper / "record.json").read_text()
    code, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH)
    assert code == 1
    assert reply["error"] == "conflict"
    assert (upper / "record.json").read_text() == before


def test_an_unknown_name_lists_the_records_of_the_whole_tree(nested, cli):
    code, reply = cli("record", "show", "billing")
    assert code == 1
    assert reply["error"] == "not_found"
    assert "auth, blueprint" in reply["hint"]


def test_the_walk_skips_symlinked_and_dot_folders(nested, repo, cli):
    # A link back up the tree would otherwise be walked forever, and a dot-folder is never a record.
    shutil.copytree(nested, repo / "blueprint" / ".auth")
    (nested / "loop").symlink_to(repo / "blueprint", target_is_directory=True)
    code, reply = cli("record", "validate")
    assert code == 0, reply
    assert reply["checked"] == 2
    code, reply = cli("record", "show", "auth")
    assert code == 0, reply
