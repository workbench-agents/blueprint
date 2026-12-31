import json

from tests.plugin.cli.blueprint.support import AUTH, COUNTERS, SYSTEM


def test_init_creates_the_top_record_and_replies_as_record_create(repo, cli):
    code, reply = cli("tree", "init", stdin=SYSTEM)
    assert code == 0, reply
    folder = repo / "blueprint" / "blueprint"
    assert reply["folder"] == str(folder)
    expected = SYSTEM | {"schema_version": 1, "next_number": COUNTERS}
    assert reply["record"] == expected
    assert json.loads((folder / "record.json").read_text()) == expected


def test_the_top_record_need_not_be_a_system(repo, cli):
    code, reply = cli("tree", "init", stdin=AUTH)
    assert code == 0, reply
    assert reply["folder"] == str(repo / "blueprint" / "auth")


def test_a_second_init_is_a_conflict_that_names_the_top_record(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    for again in (SYSTEM, {"name": "Billing", "short_name": "billing", "types": ["code"]}):
        code, reply = cli("tree", "init", stdin=again)
        assert code == 1
        assert reply["error"] == "conflict"
        assert reply["message"] == f"The tree already has its top record, in {repo / 'blueprint' / 'blueprint'}."
        assert "record create --under" in reply["hint"]
    assert sorted(path.name for path in (repo / "blueprint").iterdir()) == ["blueprint"]


def test_a_file_in_the_records_folder_is_not_a_tree(repo, cli):
    (repo / "blueprint" / "notes").mkdir(parents=True)
    (repo / "blueprint" / "README.md").write_text("Records.")
    code, reply = cli("tree", "init", stdin=SYSTEM)
    assert code == 0, reply


def test_init_refuses_a_record_it_cannot_read(repo, cli):
    code, reply = cli("tree", "init", stdin=SYSTEM | {"components": ["cli"]})
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "components:" in reply["message"]
    assert not (repo / "blueprint").exists()


def test_each_misplaced_top_record_is_named_and_nothing_is_written(repo, cli):
    for name in ("auth", "billing"):
        (repo / "blueprint" / name).mkdir(parents=True)
        (repo / "blueprint" / name / "record.json").write_text("{}")
    code, reply = cli("tree", "init", stdin=SYSTEM)
    assert (code, reply["error"]) == (1, "conflict")
    assert str(repo / "blueprint" / "auth") in reply["message"]
    assert str(repo / "blueprint" / "billing") in reply["message"]
    assert not (repo / "blueprint" / "blueprint").exists()
    for name in ("auth", "billing"):
        assert (repo / "blueprint" / name / "record.json").read_text() == "{}"
