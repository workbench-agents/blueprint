import contextlib
import io
import json
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import build_linked_repo
from tests.plugin.cli.blueprint.support import AUTH, run


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture(scope="session")
def linked_template(tmp_path_factory) -> Path:
    # Built before any test has patched something, and once, as it takes some ten git and CLI calls. A test gets a copy.
    folder = tmp_path_factory.mktemp("linked")
    with contextlib.chdir(folder):
        build_linked_repo(folder)
    return folder


class Cli:
    """Runs a command as the launcher would, and gives its exit status and its reply."""

    def __init__(self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, linked: Path) -> None:
        self.capsys = capsys
        self.monkeypatch = monkeypatch
        self.linked = linked

    def __call__(self, *argv: str, stdin: object = None) -> tuple[int, dict]:
        text = stdin if isinstance(stdin, str) else json.dumps(stdin)
        self.monkeypatch.setattr("sys.stdin", io.StringIO(text))
        return run(self.capsys, *argv)


@pytest.fixture
def cli(linked_template, capsys, monkeypatch) -> Cli:
    return Cli(capsys, monkeypatch, linked_template)


@pytest.fixture
def auth(repo, cli) -> Path:
    """The repository with the record auth at the top of its tree; gives the record's folder."""
    cli("tree", "init", stdin=AUTH)
    return repo / "blueprint" / "auth"
