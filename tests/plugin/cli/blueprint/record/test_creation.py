import pytest

from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, record_file

UNDER = ("record", "create", "--under", "blueprint")
CLI_RECORD = {"name": "The CLI", "short_name": "cli", "types": ["code"]}


def test_creating_the_same_record_twice_is_a_conflict(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli(*UNDER, stdin=AUTH)
    path = repo / "blueprint" / "blueprint" / "auth" / "record.json"
    before = path.read_text()
    code, reply = cli(*UNDER, stdin=AUTH | {"name": "Another"})
    assert code == 1
    assert reply["error"] == "conflict"
    assert "record show auth" in reply["hint"]
    assert path.read_text() == before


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


def test_an_unknown_record_with_no_tree_names_tree_init(repo, cli):
    code, reply = cli("record", "create", "--under", "blueprint", stdin=CLI_RECORD)
    assert (code, reply["error"]) == (1, "not_found")
    assert reply["hint"] == "Records here: none yet. `blueprint tree init` creates the top record of the tree."
    assert not (repo / "blueprint").exists()
