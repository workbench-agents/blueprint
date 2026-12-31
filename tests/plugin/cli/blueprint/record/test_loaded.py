from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import IO

import pytest

from blueprint.links import store as links
from blueprint.record import loaded
from tests.plugin.cli.blueprint.links.support import LINK, linked_repo
from tests.plugin.cli.blueprint.support import AUTH, NO_DATA, SYSTEM, UNIT, lock_is_held

IN_STEP = {
    "unit": "auth:D002", "confidence": "high", "reason": "Read.", "claims": [{"claim": "x", "mark": "holds"} | LINK],
}  # fmt: skip


@pytest.fixture
def reads(monkeypatch) -> Counter[str]:
    # How often each file of a record is read, by its name.
    counted: Counter[str] = Counter()
    opened = Path.open

    def counting(path: Path, *args, **kwargs) -> IO:
        if path.suffix == ".json":
            counted[f"{path.parent.name}/{path.name}"] += 1
        return opened(path, *args, **kwargs)

    # What read_bytes and read_text open a file with.
    monkeypatch.setattr(Path, "open", counting)
    return counted


@pytest.mark.parametrize(
    "argv",
    [
        ["record", "show", "auth", "--links", "--citations"],
        ["record", "validate", "auth"],
        ["record", "validate"],
        ["unit", "remove", "auth", "--unit", "R001"],
        ["links", "check"],
        ["links", "show", "src/login.py"],
        ["badge", "show"],
        ["coverage", "show"],
        ["coverage", "gaps"],
        ["verify", "show"],
        ["verify", "show", "auth"],
    ],
)
def test_a_command_reads_each_file_of_a_record_once(repo, cli, reads, argv):
    linked_repo(repo, cli)
    # With an outline, and the code named, which badge show and coverage measure.
    assert cli("outline", "revise", "auth", stdin={"declared_sections": [], "not_applicable": [NO_DATA]})[0] == 0
    (repo / ".workbench.toml").write_text('[blueprint]\nversion = "0.1.0"\n\n[blueprint.coverage]\ncode = ["src"]\n')
    reads.clear()
    code, reply = cli(*argv)
    assert code == 0, reply
    assert {"auth/D001.json", ".links/D001.links.json"} <= reads.keys()
    assert argv[0] != "record" or "auth/outline.json" in reads
    assert max(reads.values()) == 1, reads


@pytest.mark.parametrize(
    ("argv", "sent"),
    [
        (["unit", "create", "auth", "--kind", "D"], UNIT | {"title": "Third"}),
        (["unit", "revise", "auth", "--unit", "D002"], UNIT | {"title": "Third"}),
        (["unit", "link", "auth", "--unit", "D002"], LINK),
        (["outline", "revise", "auth"], {"declared_sections": [], "not_applicable": [NO_DATA]}),
        (["sync", "judge"], {"units": [IN_STEP]}),
    ],
)
def test_a_command_that_writes_reads_each_file_of_a_record_once(repo, cli, reads, argv, sent):
    linked_repo(repo, cli)
    reads.clear()
    code, reply = cli(*argv, stdin=sent)
    assert code == 0, reply
    assert reads["auth/record.json"] == 1
    assert max(reads.values()) == 1, reads


def test_the_wording_of_a_cited_unit_that_a_link_keeps_comes_from_the_same_reading(repo, cli, reads):
    linked_repo(repo, cli)
    cites = UNIT | {"title": "Hash them", "why": "As [[D001]] says."}
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=cites)[0] == 0
    reads.clear()
    code, reply = cli("sync", "judge", stdin={"units": [IN_STEP]})
    assert code == 0, reply
    assert reads["auth/D001.json"] == 1


@pytest.mark.parametrize("argv", [["show", "blueprint"], ["validate", "blueprint"], ["validate"]])
def test_a_system_and_the_records_beneath_it_are_each_read_once(repo, cli, reads, argv):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    reads.clear()
    code, reply = cli("record", *argv)
    assert code == 0, reply
    assert reads == {"blueprint/record.json": 1, "auth/record.json": 1}


def test_show_of_one_unit_reads_no_file_of_another(repo, cli, reads):
    linked_repo(repo, cli)
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    reads.clear()
    assert cli("record", "show", "auth", "--unit", "D001", "--links")[0] == 0
    assert reads == {
        "auth/record.json": 1, "auth/next-D.json": 1, "auth/next-R.json": 1, "auth/D001.json": 1,
        ".links/D001.links.json": 1,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("argv", "sent"),
    [
        (["unit", "create", "auth", "--kind", "D"], UNIT | {"title": "Third"}),
        (["unit", "revise", "auth", "--unit", "D001"], UNIT),
        (["unit", "link", "auth", "--unit", "D001"], LINK),
        (["unit", "remove", "auth", "--unit", "R001"], None),
        (["outline", "revise", "auth"], {"declared_sections": [], "not_applicable": [NO_DATA]}),
    ],
)
def test_a_record_a_command_writes_to_is_read_only_once_it_is_locked(repo, cli, monkeypatch, argv, sent):
    linked_repo(repo, cli)
    held = []

    def probed(read: Callable[..., object]) -> Callable[..., object]:
        def call(path: Path, *rest: object) -> object:
            held.append(lock_is_held(repo / "blueprint" / "auth"))
            return read(path, *rest)

        return call

    for read in ("read_record", "read_counter", "unit_numbers", "read_unit"):
        monkeypatch.setattr(loaded, read, probed(getattr(loaded, read)))
    monkeypatch.setattr(links, "read_links", probed(links.read_links))
    code, reply = cli(*argv, stdin=sent)
    assert code == 0, reply
    assert set(held) == {True}
