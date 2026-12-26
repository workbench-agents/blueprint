import json
import shutil
from pathlib import Path

import pytest

from blueprint.shared import repo as repo_module
from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, add_unit, record_file


@pytest.fixture
def auth(repo, cli) -> None:
    cli("tree", "init", stdin=AUTH)


def validated(cli, *argv: str) -> dict:
    code, reply = cli("record", "validate", *argv)
    assert code == 0, reply
    return reply


def issues(cli) -> list[dict]:
    reply = validated(cli, "auth")
    assert reply["valid"] is (not reply["issues"])
    return reply["issues"]


def kinds(found: list[dict]) -> list[str]:
    return [issue["kind"] for issue in found]


def structure(found: list[dict]) -> dict[str | None, str]:
    # Each structure issue's file, or None for one outside the record's folder, with its problem.
    return {issue.get("file"): issue["problem"] for issue in found if issue["kind"] == "structure"}


def test_a_file_that_is_no_part_of_the_record_is_a_structure_issue(repo, auth, cli):
    folder = repo / "blueprint" / "auth"
    for name in ("notes.json", "D1.json", "D0001.json", "README.md"):
        (folder / name).write_text("{}")
    (folder / "d001.json").write_text("{}")
    found = issues(cli)
    assert kinds(found) == ["file_name", *["structure"] * 4]
    assert list(structure(found)) == ["D0001.json", "D1.json", "README.md", "notes.json"]
    assert "outline.json, its unit files, its .links folder and the folders of its records" in found[1]["problem"]
    assert "move it out of blueprint/ or remove it" in found[1]["fix"]


def test_a_name_that_starts_with_a_dot_is_skipped(repo, auth, cli):
    # What the operating system leaves, and the temporary file of a write that is under way.
    folder = repo / "blueprint" / "auth"
    (folder / ".DS_Store").write_text("")
    (folder / ".D001.json.123.tmp").write_text("{}")
    (folder / ".cache").mkdir()
    (repo / "blueprint" / ".DS_Store").write_text("")
    assert issues(cli) == []


def test_a_folder_without_a_record_file_is_a_structure_issue_and_what_it_holds_is_not(repo, auth, cli):
    folder = repo / "blueprint" / "auth"
    (folder / "drafts" / "old").mkdir(parents=True)
    (folder / "drafts" / "notes.md").write_text("")
    (folder / "d001.json").mkdir()
    found = issues(cli)
    assert list(structure(found)) == ["d001.json", "drafts"]
    assert "holds no record.json" in found[1]["problem"]
    assert "record create --under" in found[1]["fix"]


def test_with_no_record_a_fault_in_the_records_folder_is_not_reported(repo, cli):
    (repo / "blueprint" / "drafts").mkdir(parents=True)
    (repo / "blueprint" / "notes.md").write_text("")
    reply = validated(cli)
    assert (reply["valid"], reply["checked"], reply["invalid"]) == (True, 0, {})


def test_a_folder_record_create_has_not_written_into_yet_is_reported_until_the_write_ends(repo, cli, monkeypatch):
    cli("tree", "init", stdin=SYSTEM)
    write = repo_module.write_json
    during: list[dict] = []

    def validated_first(path: Path, data: object) -> None:
        during.append(validated(cli, "blueprint"))
        write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(repo_module, "write_json", validated_first)
        code, reply = cli("record", "create", "--under", "blueprint", stdin=AUTH)
    assert code == 0, reply
    [seen] = during
    assert list(structure(seen["issues"])) == ["auth"]
    assert "holds no record.json" in seen["issues"][0]["problem"]
    assert validated(cli, "blueprint")["issues"] == []


def test_a_linked_folder_is_a_structure_issue(repo, auth, cli):
    (repo / "blueprint" / "auth" / "loop").symlink_to(repo / "blueprint", target_is_directory=True)
    found = issues(cli)
    assert list(structure(found)) == ["loop"]
    assert "does not follow links" in found[0]["problem"]


def test_a_dot_folder_that_holds_a_record_file_is_a_structure_issue(repo, auth, cli):
    hidden = repo / "blueprint" / "auth" / ".billing"
    hidden.mkdir()
    shutil.copy(record_file(repo), hidden / "record.json")
    shutil.copytree(hidden, repo / "blueprint" / ".billing")
    found = issues(cli)
    assert kinds(found) == ["structure", "structure"]
    assert found[0]["file"] == ".billing"
    assert "starts with a dot" in found[0]["problem"]
    assert "file" not in found[1]
    assert str(repo / "blueprint" / ".billing") in found[1]["problem"]


def test_a_record_that_holds_records_and_is_no_system_is_a_structure_issue(repo, auth, cli):
    child = repo / "blueprint" / "auth" / "billing"
    child.mkdir()
    (child / "record.json").write_text(record_file(repo).read_text().replace('"auth"', '"billing"'))
    [issue] = issues(cli)
    assert (issue["file"], issue["kind"]) == ("record.json", "structure")
    assert "holds the records billing, but it is not a system" in issue["problem"]
    assert validated(cli, "billing")["valid"] is True


def test_a_record_file_that_cannot_be_read_hides_whether_the_record_may_hold_records(repo, auth, cli):
    (repo / "blueprint" / "auth" / "billing").mkdir()
    (repo / "blueprint" / "auth" / "billing" / "record.json").write_text(record_file(repo).read_text())
    record_file(repo).write_text("not json")
    assert kinds(issues(cli)) == ["record_file"]


def test_anything_beside_the_top_records_folder_is_a_structure_issue_of_the_top_record(repo, auth, cli):
    (repo / "blueprint" / "README.md").write_text("")
    (repo / "blueprint" / "notes").mkdir()
    found = issues(cli)
    assert kinds(found) == ["structure", "structure"]
    assert all("file" not in issue for issue in found)
    assert str(repo / "blueprint" / "README.md") in found[0]["problem"]
    assert "holds the top record's folder alone" in found[1]["problem"]


def test_a_folder_above_the_top_record_is_a_structure_issue_of_the_top_record(repo, auth, cli):
    (repo / "blueprint" / "old").mkdir()
    (repo / "blueprint" / "auth").rename(repo / "blueprint" / "old" / "auth")
    [issue] = issues(cli)
    assert "file" not in issue
    assert issue["problem"].startswith(f"{repo / 'blueprint' / 'old'} holds {repo / 'blueprint' / 'old' / 'auth'},")


def test_two_top_records_each_report_the_other(repo, auth, cli):
    shutil.copytree(repo / "blueprint" / "auth", repo / "blueprint" / "billing")
    edit = record_file(repo, "billing")
    edit.write_text(edit.read_text().replace('"auth"', '"billing"'))
    reply = validated(cli)
    assert reply["invalid"] == {name: {"issues": 1, "kinds": {"structure": 1}} for name in ("auth", "billing")}


def test_two_records_with_one_short_name_are_each_reported_and_the_name_is_refused(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    cli("record", "create", "--under", "blueprint", stdin=SYSTEM | {"short_name": "billing"})
    first = repo / "blueprint" / "blueprint" / "auth"
    shutil.copytree(first, repo / "blueprint" / "blueprint" / "billing" / "auth")
    reply = validated(cli)
    assert reply["invalid"] == {"auth": {"issues": 2, "kinds": {"structure": 2}}}
    code, refused = cli("record", "validate", "auth")
    assert (code, refused["error"]) == (1, "conflict")


def test_structure_issues_come_last_in_a_records_list(repo, auth, cli):
    add_unit(repo, "D001", title="")
    (repo / "blueprint" / "auth" / "notes.md").write_text("")
    assert kinds(issues(cli)) == ["counter", "unit_file", "structure"]


def test_a_record_from_a_newer_blueprint_refuses_only_its_own_validation(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=SYSTEM | {"short_name": "billing"})
    cli("record", "create", "--under", "billing", stdin=AUTH)
    billing = repo / "blueprint" / "blueprint" / "billing" / "record.json"
    billing.write_text(json.dumps(json.loads(billing.read_text()) | {"schema_version": 99}))
    assert validated(cli, "auth")["valid"] is True
    code, refused = cli("record", "validate", "billing")
    assert (code, refused["error"]) == (1, "environment")
