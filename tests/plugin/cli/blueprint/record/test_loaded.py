from collections import Counter
from pathlib import Path
from typing import IO

import pytest

from tests.plugin.cli.blueprint.links.support import linked_repo
from tests.plugin.cli.blueprint.support import AUTH, SYSTEM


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
        ["verify", "show", "auth"],
    ],
)
def test_a_command_reads_each_file_of_a_record_once(repo, cli, reads, argv):
    linked_repo(repo, cli)
    reads.clear()
    code, reply = cli(*argv)
    assert code == 0, reply
    assert {"auth/D001.json", ".links/D001.links.json"} <= reads.keys()
    assert max(reads.values()) == 1, reads


@pytest.mark.parametrize("argv", [["show", "blueprint"], ["validate", "blueprint"], ["validate"]])
def test_a_system_and_the_records_beneath_it_are_each_read_once(repo, cli, reads, argv):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    reads.clear()
    code, reply = cli("record", *argv)
    assert code == 0, reply
    assert reads == {"blueprint/record.json": 1, "auth/record.json": 1}
