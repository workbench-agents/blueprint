from pathlib import Path

import pytest

from blueprint.tree import store as tree
from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, lock_is_held, record_file

UNDER = ("record", "create", "--under", "blueprint")
CLI_RECORD = {"name": "The CLI", "short_name": "cli", "types": ["code"]}


def test_creating_the_same_record_twice_is_a_conflict(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    path = repo / "blueprint" / "blueprint" / "auth" / "record.json"
    before = path.read_text()
    for again in (AUTH, AUTH | {"name": "Another"}):
        code, reply = cli(*UNDER, stdin=again)
        assert code == 1
        assert reply["error"] == "conflict"
        assert "record show auth" in reply["hint"]
        assert path.read_text() == before


def test_a_name_a_record_elsewhere_in_the_tree_holds_is_refused(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    cli(*UNDER, stdin=SYSTEM | {"short_name": "lifecycle"})
    code, reply = cli("record", "create", "--under", "lifecycle", stdin=AUTH)
    assert (code, reply["error"]) == (1, "conflict"), reply
    assert not (repo / "blueprint" / "blueprint" / "lifecycle" / "auth").exists()


def test_a_name_held_elsewhere_in_the_tree_is_refused_with_the_folder_that_has_it(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    cli(*UNDER, stdin=SYSTEM | {"short_name": "lifecycle"})
    _, reply = cli("record", "create", "--under", "lifecycle", stdin=AUTH)
    assert reply["message"].endswith(f" in {repo / 'blueprint' / 'blueprint' / 'auth'}.")


def test_a_name_whose_folder_holds_a_record_file_the_walk_skips_is_refused_with_that_folder(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    top = repo / "blueprint" / "blueprint"
    (top / "auth").symlink_to(top, target_is_directory=True)
    _, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH)
    assert reply["error"] == "conflict"
    assert f"already exists in {top / 'auth'}." in reply["message"]


def test_the_place_and_the_name_of_a_new_record_are_checked_under_the_lock_of_the_repository(repo, cli, monkeypatch):
    cli("tree", "init", stdin=SYSTEM)
    held = []
    walk = tree.records_under

    def probed(top: Path) -> list[Path]:
        held.append(lock_is_held(repo))
        return walk(top)

    monkeypatch.setattr(tree, "records_under", probed)
    code, reply = cli(*UNDER, stdin=AUTH)
    assert code == 0, reply
    assert held == [True, True]


def test_a_record_is_created_in_the_folder_of_the_record_it_goes_under(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin={"name": "The lifecycle", "short_name": "lifecycle", "types": ["system"]})
    code, reply = cli("record", "create", "--under", "lifecycle", stdin=CLI_RECORD)
    assert code == 0, reply
    folder = repo / "blueprint" / "blueprint" / "lifecycle" / "cli"
    assert reply["folder"] == str(folder)
    assert (folder / "record.json").is_file()
    assert set(reply["record"]) == {"name", "short_name", "types", "schema_version", "next_number"}


def test_under_is_required_and_its_hint_names_tree_init_when_there_is_no_tree(repo, cli):
    code, reply = cli("record", "create", stdin="not even JSON")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "--under is missing" in reply["message"]
    assert "blueprint tree init" in reply["hint"]
    assert not (repo / "blueprint").exists()

    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "tree init" not in reply["hint"]
    assert "Records here: blueprint." in reply["hint"]
    assert not (repo / "blueprint" / "blueprint" / "cli").exists()


def test_under_has_to_name_a_record(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", "--under", "billing", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "not_found"
    assert "billing" in reply["message"]
    assert "record create --under <short_name>" in reply["hint"]
    assert not any((repo / "blueprint").rglob("cli"))


def test_under_has_to_be_a_short_name(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    code, reply = cli("record", "create", "--under", "blueprint/x", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert not any((repo / "blueprint").rglob("cli"))


@pytest.mark.parametrize("text", ["{", '{"schema_version": 2}'])
def test_a_record_under_one_whose_file_cannot_be_used_is_not_created(repo, cli, text):
    cli("tree", "init", stdin=SYSTEM)
    record_file(repo, "blueprint").write_text(text)
    code, reply = cli(*UNDER, stdin=CLI_RECORD)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert not (repo / "blueprint" / "blueprint" / "cli").exists()


def test_under_has_to_name_a_system(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    code, reply = cli("record", "create", "--under", "auth", stdin=CLI_RECORD)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "--under: 'auth' is not a record with the type system" in reply["message"]
    assert not any((repo / "blueprint").rglob("cli"))


def test_a_record_that_is_a_system_among_other_types_holds_records(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH | {"types": ["code", "system"]})
    code, reply = cli("record", "create", "--under", "auth", stdin=CLI_RECORD)
    assert code == 0, reply
    assert cli("record", "validate", "auth")[1]["issues"] == []


def test_an_unknown_record_with_no_tree_names_tree_init(repo, cli):
    code, reply = cli("record", "create", "--under", "blueprint", stdin=CLI_RECORD)
    assert (code, reply["error"]) == (1, "not_found")
    assert reply["hint"] == "Records here: none yet. `blueprint tree init` creates the top record of the tree."
    assert not (repo / "blueprint").exists()
