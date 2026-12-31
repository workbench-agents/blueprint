import shutil
from pathlib import Path

import pytest

from blueprint.record import loaded
from blueprint.record.model import RecordFile
from blueprint.record.store import Fault
from tests.plugin.cli.blueprint.links.support import linked_repo
from tests.plugin.cli.blueprint.support import AUTH, COUNTERS, edit_record, links_file, lock_is_held, record_file

CLAIM = {"claim": "login checks"}
# What each command that judges many units takes for one unit.
SYNC = {"confidence": "high", "reason": "Read.", "claims": [CLAIM | {"mark": "differs"}]}
VERIFY = {"seen": "x", "claims": [CLAIM | {"mark": "not_code", "note": "A rule for people."}]}


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_a_record_is_read_only_once_it_is_locked(repo, cli, monkeypatch, noun, judged):
    linked_repo(repo, cli)
    held = []
    read = loaded.read_record

    def probed(folder: Path) -> RecordFile | Fault:
        held.append(lock_is_held(folder))
        return read(folder)

    monkeypatch.setattr(loaded, "read_record", probed)
    cli(noun, "judge", stdin={"units": [{"unit": "auth:D001"} | judged]})
    assert held == [True]


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_every_record_judged_is_locked_before_any_is_read(repo, cli, monkeypatch, noun, judged):
    edit_record(linked_repo(repo, cli), types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    folders = [record_file(repo).parent, record_file(repo).parent / "billing"]
    held = []
    read = loaded.read_record

    def probed(folder: Path) -> RecordFile | Fault:
        held.append([lock_is_held(each) for each in folders])
        return read(folder)

    monkeypatch.setattr(loaded, "read_record", probed)
    cli(noun, "judge", stdin={"units": [{"unit": unit} | judged for unit in ("auth:D001", "billing:D001")]})
    assert held == [[True, True], [True, True]]


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_every_record_that_cannot_be_used_is_named_at_once(repo, cli, noun, judged):
    linked_repo(repo, cli)
    record_file(repo).write_text("{")
    units = [{"unit": unit} | judged for unit in ("nobody:D001", "auth:D001", "absent:D001")]
    code, reply = cli(noun, "judge", stdin={"units": units})
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    told = [reply["message"].index(name) for name in ("'absent'", "auth/record.json", "'nobody'")]
    assert told == sorted(told)


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_the_hint_says_what_to_do_about_each_record_that_cannot_be_used(repo, cli, noun, judged):
    linked_repo(repo, cli)
    record_file(repo).write_text("{")
    hints = [cli("record", "show", name)[1]["hint"] for name in ("auth", "nobody")]
    units = [{"unit": unit} | judged for unit in ("nobody:D001", "auth:D001")]
    _, reply = cli(noun, "judge", stdin={"units": units})
    assert sorted(hints, key=reply["hint"].index) == hints


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_a_name_two_records_hold_is_a_conflict_also_beside_another_fault(repo, cli, noun, judged):
    linked_repo(repo, cli)
    folder = record_file(repo).parent
    shutil.copytree(folder, folder / "auth")
    units = [{"unit": unit} | judged for unit in ("nobody:D001", "auth:D001")]
    code, reply = cli(noun, "judge", stdin={"units": units})
    assert (code, reply["error"]) == (1, "conflict"), reply
    assert f"{folder}, {folder / 'auth'}" in reply["message"]


@pytest.mark.parametrize(("noun", "judged"), [("sync", SYNC), ("verify", VERIFY)])
def test_a_record_with_a_counter_too_low_is_not_judged(repo, cli, noun, judged):
    linked_repo(repo, cli)
    edit_record(repo, next_number=COUNTERS)
    code, reply = cli(noun, "judge", stdin={"units": [{"unit": "auth:D001"} | judged]})
    assert (code, reply["error"]) == (1, "conflict"), reply


def test_a_links_file_that_cannot_be_written_is_named_and_not_the_temporary_one(repo, cli):
    file = links_file(linked_repo(repo, cli), "D002")
    file.mkdir()
    holds = CLAIM | {"mark": "holds", "anchors": [{"file": "src/login.py", "start": 4, "end": 5}]}
    code, reply = cli("sync", "judge", stdin={"units": [{"unit": "auth:D002"} | SYNC | {"claims": [holds]}]})
    assert (code, reply["error"]) == (1, "environment"), reply
    assert str(file) in reply["message"]
    assert ".tmp" not in reply["message"]
