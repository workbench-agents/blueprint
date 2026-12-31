import json
import os
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import (
    AUTH,
    LINKED_LINKS,
    UNIT,
    commit_all,
    edit_record,
    links_file,
    lock_is_held,
    refused_as_damaged,
    unit_file,
    write_links,
)
from tests.plugin.cli.blueprint.unit.support import counters, titled


def test_the_kind_of_a_unit_changes_only_by_removing_it_and_creating_it_again(repo, auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    commit_all(repo)
    written = unit_file(repo, "D001").read_text()
    for argv, sent, error in (
        (["--unit", "D001", "--kind", "C"], UNIT, "invalid_input"),
        (["--unit", "D001"], UNIT | {"kind": "C"}, "invalid_input"),
        (["--unit", "D001"], UNIT | {"id": "C001"}, "invalid_input"),
        (["--unit", "C001"], UNIT, "not_found"),
    ):
        code, reply = cli("unit", "revise", "auth", *argv, stdin=sent)
        assert (code, reply["error"]) == (1, error)
    assert unit_file(repo, "D001").read_text() == written
    assert not unit_file(repo, "C001").exists()

    assert cli("unit", "remove", "auth", "--unit", "D001")[0] == 0
    code, reply = cli("unit", "create", "auth", "--kind", "C", stdin=UNIT)
    assert (code, reply["unit"]) == (0, {"id": "C001"} | UNIT)


def test_remove_deletes_several_units_with_their_links_files_and_keeps_the_numbers(three, repo, cli):
    write_links(repo, "D002", json.dumps(LINKED_LINKS))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "D002", "--unit", "R001", "--unit", "D002")
    assert code == 0, reply
    assert reply["removed"] == ["D002", "R001"]
    assert reply["folder"] == str(three)
    assert sorted(path.name for path in three.glob("*.json")) == ["D001.json", "record.json"]
    assert not links_file(repo, "D002").exists()
    assert [path.name for path in (repo / "blueprint").iterdir()] == ["auth"]
    assert counters(repo) == {"D": 3, "C": 1, "R": 2}

    code, again = cli("unit", "remove", "auth", "--unit", "D002")
    assert code == 1
    assert again["error"] == "not_found"
    _, valid = cli("record", "validate", "auth")
    assert valid["valid"], valid


def test_the_links_file_of_every_unit_removed_goes_with_it(three, repo, cli):
    for number in ("D001", "D002"):
        write_links(repo, number, json.dumps(LINKED_LINKS))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "D001", "--unit", "R001", "--unit", "D002")
    assert code == 0, reply
    assert not list(three.glob(".links/*.json"))


def test_the_units_removed_are_named_in_the_order_given(three, repo, cli):
    commit_all(repo)
    _, reply = cli("unit", "remove", "auth", "--unit", "R001", "--unit", "D002")
    assert reply["removed"] == ["R001", "D002"]


def test_remove_refuses_a_unit_another_belongs_to_unless_both_go(three, cli):
    code, reply = cli("unit", "remove", "auth", "--unit", "D001", "--unit", "D002")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert "R001 belongs to D001" in reply["message"]
    assert "D002 belongs" not in reply["message"]
    assert (three / "D001.json").is_file()
    assert (three / "D002.json").is_file()

    code, reply = cli("unit", "remove", "auth", "--unit", "D001", "--unit", "D002", "--unit", "R001")
    assert code == 0, reply


def test_remove_waits_while_a_unit_left_behind_is_damaged(three, cli):
    # It may belong to the unit to remove.
    (three / "C001.json").write_text(json.dumps({"id": "C001", "of": "D002"}))
    refused_as_damaged(cli("unit", "remove", "auth", "--unit", "D002"), "blueprint/auth/C001.json")
    assert (three / "D002.json").exists()


def test_a_damaged_unit_is_removed(three, repo, cli):
    (three / "R001.json").write_text("{")
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 0, reply
    assert not (three / "R001.json").exists()


def test_a_damaged_links_file_does_not_stop_the_removal_of_another_unit(three, repo, cli):
    write_links(repo, "D001", "{")
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 0, reply
    assert not (three / "R001.json").exists()


@pytest.mark.parametrize("where", ["D001.json", ".links/D001.links.json"])
def test_remove_refuses_a_unit_named_elsewhere(three, repo, cli, where):
    path = three / where
    if where.startswith(".links"):
        path.parent.mkdir()
        data = LINKED_LINKS | {"references": {"auth:R001": "0" * 16}}
    else:
        data = json.loads(path.read_text())
        data["statement"] = "As [[R001]] says, and [[D002]] is gone with it."
    path.write_text(json.dumps(data))
    commit_all(repo)

    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert f"auth/{where} names auth:R001" in reply["message"]
    assert ("blueprint unit link" in reply["hint"]) == where.startswith(".links")


def test_remove_refuses_a_unit_named_in_a_file_that_comes_after_its_own(three, repo, cli):
    path = three / "R001.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"statement": "Unlike [[D002]]."}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "D002")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/R001.json names auth:D002" in reply["message"]


@pytest.mark.parametrize("numbers", [("R001", "D002"), ("D002", "R001")])
def test_none_of_several_units_is_removed_while_one_of_them_is_named_elsewhere(three, repo, cli, numbers):
    path = three / "D001.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"statement": "As [[R001]] says."}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", *(word for number in numbers for word in ("--unit", number)))
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/D001.json names auth:R001" in reply["message"]
    assert all((three / f"{number}.json").is_file() for number in numbers)


def test_a_removal_stopped_by_a_unit_and_its_links_file_tells_to_link_it_again(three, repo, cli):
    # The usual case: the unit is linked and still cites the one to remove.
    path = three / "D001.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"statement": "As [[R001]] says."}))
    write_links(repo, "D001", json.dumps(LINKED_LINKS | {"references": {"auth:R001": "0" * 16}}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/D001.json names auth:R001" in reply["message"]
    assert "auth/.links/D001.links.json names auth:R001" in reply["message"]
    assert "blueprint unit link" in reply["hint"]


def test_a_links_file_without_its_unit_that_stops_a_removal_is_left_to_the_user(three, repo, cli):
    # As a merge leaves it, when one side removed the unit and the other linked it: unit link finds no unit.
    write_links(repo, "D003", json.dumps(LINKED_LINKS | {"references": {"auth:R001": "0" * 16}}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/.links/D003.links.json names auth:R001" in reply["message"]
    assert "When it has no unit" in reply["hint"]
    assert "tell the user to remove the file" in reply["hint"]


def test_a_unit_only_mentioned_in_the_texts_of_a_links_file_is_removed(three, repo, cli):
    held = json.loads(json.dumps(LINKED_LINKS))
    held["anchors"][0]["name"] = "as auth:R001, but shorter"
    held["unproven"] = [{"claim": "not as auth:R001", "note": "auth:R001 has the test"}]
    write_links(repo, "D001", json.dumps(held))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 0, reply


@pytest.mark.parametrize(
    "damage",
    [
        "<<<<<<< auth:R001",
        # As an earlier Blueprint wrote it, when a unit had a revision.
        '{"revision": 1, "references": {"auth:R001": ""}}',
    ],
)
def test_a_damaged_links_file_that_names_the_unit_still_stops_a_removal(three, repo, cli, damage):
    write_links(repo, "D001", damage)
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth/.links/D001.links.json names auth:R001" in reply["message"]


def test_a_links_folder_that_cannot_be_read_stops_a_removal(three, billing, cli, monkeypatch):
    # It may hold a reference. The error is raised by the test, as root may read any folder.
    other = billing / ".links"
    other.mkdir()

    def refusing(name: str) -> None:
        listed = getattr(os, name)

        def probed(path: str | Path = ".") -> object:
            if Path(path) == other:
                raise PermissionError(13, "Permission denied", str(path))
            return listed(path)

        monkeypatch.setattr(os, name, probed)

    refusing("listdir")
    refusing("scandir")
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "environment"), reply
    assert str(other) in reply["message"]
    assert (three / "R001.json").is_file()


def test_a_reference_from_a_unit_removed_with_it_does_not_count(three, repo, cli):
    path = three / "D002.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"statement": "Unlike [[R001]]."}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "D002", "--unit", "R001")
    assert code == 0, reply


@pytest.mark.parametrize("change", ["untracked", "modified"])
def test_remove_refuses_units_git_does_not_hold(three, repo, cli, change):
    if change == "untracked":
        cli("unit", "create", "auth", "--kind", "C", stdin=titled("New"))
        number = "C001"
    else:
        (three / "R001.json").write_text(json.dumps({"id": "R001"}))
        number = "R001"
    code, reply = cli("unit", "remove", "auth", "--unit", number)
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert f"{number}.json" in reply["message"]
    assert (three / f"{number}.json").is_file()


@pytest.mark.parametrize("changed", ["D002", "R001"])
def test_one_unit_git_does_not_hold_keeps_the_others_too(three, cli, changed):
    path = three / f"{changed}.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"why": "Not committed."}))
    before = {file: file.read_text() for file in three.glob("*.json")}
    code, reply = cli("unit", "remove", "auth", "--unit", "D002", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert {file: file.read_text() for file in three.glob("*.json")} == before


def test_what_git_holds_is_checked_under_the_records_lock(three, cli, monkeypatch):
    held = []
    monkeypatch.setattr("blueprint.shared.repo.uncommitted", lambda _root, _paths: held.append(lock_is_held(three)))
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0
    assert held == [True]


def test_remove_holds_the_records_lock(three, cli, monkeypatch):
    held = []
    monkeypatch.setattr("blueprint.shared.repo.discard", lambda paths: held.append(lock_is_held(three)))
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0
    assert held == [True]


@pytest.mark.parametrize("argv", [[], ["auth"], ["auth", "--unit", "D1"], ["auth", "D001"]])
def test_remove_needs_a_record_and_well_formed_units(repo, auth, cli, argv):
    code, reply = cli("unit", "remove", *argv)
    assert code == 1
    assert reply["error"] == "invalid_input"


def test_remove_refuses_a_unit_another_record_names(three, repo, cli):
    edit_record(repo, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    cli("unit", "create", "billing", "--kind", "D", stdin=titled("Bill", statement="Signs in as [[auth:R001]] says."))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert "billing/D001.json names auth:R001" in reply["message"]


def test_a_unit_file_a_merge_left_in_conflict_still_stops_the_removal_of_what_it_links_to(billing, repo, cli):
    (billing / "D001.json").write_text('<<<<<<< HEAD\n  "statement": "As [[auth:R001]] says.",\n=======\n')
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "billing/D001.json names auth:R001" in reply["message"]


def test_remove_refuses_a_links_file_git_does_not_hold(three, repo, cli):
    write_links(repo, "D002", "{}")
    code, reply = cli("unit", "remove", "auth", "--unit", "D002")
    assert code == 1
    assert reply["error"] == "not_allowed_now"
    assert "D002.links.json" in reply["message"]


def test_remove_refuses_a_file_git_ignores(three, repo, cli):
    (repo / ".gitignore").write_text(".links/\n")
    commit_all(repo)
    write_links(repo, "D002", json.dumps(LINKED_LINKS))
    code, reply = cli("unit", "remove", "auth", "--unit", "D002")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "D002.links.json" in reply["message"]
    assert "stops ignoring it" in reply["hint"]
    assert links_file(repo, "D002").is_file()


def test_one_missing_unit_removes_none(three, cli):
    code, reply = cli("unit", "remove", "auth", "--unit", "R001", "--unit", "D009")
    assert code == 1
    assert reply["error"] == "not_found"
    assert "D009" in reply["message"]
    assert (three / "R001.json").is_file()


def test_a_missing_unit_named_before_one_that_is_there_is_not_found(three, cli):
    code, reply = cli("unit", "remove", "auth", "--unit", "D009", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_found")
    assert (three / "R001.json").is_file()


def test_a_unit_named_in_free_text_and_not_in_a_link_is_removed(three, repo, cli):
    path = three / "D001.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"statement": "Unlike auth:R001 and R001."}))
    commit_all(repo)
    code, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert code == 0, reply
