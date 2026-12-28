import io

import pytest

from blueprint.cli.main import main
from tests.plugin.cli.blueprint.support import parse_reply


@pytest.mark.parametrize("text", ["name: auth", "[" * 100_000])
def test_input_that_is_not_json_is_refused(repo, cli, text):
    code, reply = cli("tree", "init", stdin=text)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "record schema" in reply["hint"]


def test_bytes_that_are_not_utf_8_are_refused(repo, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"\xff\xfe"), encoding="utf-8"))
    assert main(["tree", "init"]) == 1
    reply = parse_reply(capsys.readouterr().out)
    assert reply["error"] == "invalid_input"
    assert "UTF-8" in reply["message"]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize("stdin", [io.StringIO(""), io.StringIO(" \n"), Terminal("typed"), None])
def test_nothing_on_standard_input_is_refused_without_waiting(repo, capsys, monkeypatch, stdin):
    monkeypatch.setattr("sys.stdin", stdin)
    assert main(["tree", "init"]) == 1
    reply = parse_reply(capsys.readouterr().out)
    assert reply["error"] == "invalid_input"
    assert "Nothing was sent" in reply["message"]
