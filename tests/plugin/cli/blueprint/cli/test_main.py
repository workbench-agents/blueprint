import pytest

from blueprint.cli.index import COMMANDS
from blueprint.cli.main import main
from blueprint.shared.command import Command
from blueprint.shared.reply import Partial
from tests.plugin.cli.blueprint.support import FAILURE_KEYS, register, run


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["nope"],
        ["status"],
        ["show", "status"],
        ["record"],
        ["record", "nope"],
        ["rec", "show"],
        ["record show", "auth"],
        ["record", "show auth"],
    ],
)
def test_unknown_command_says_what_can_be_run(capsys, argv):
    code, reply = run(capsys, *argv)
    assert code == 1
    assert set(reply) == FAILURE_KEYS
    assert reply["error"] == "unknown_command"
    assert "blueprint status show" in reply["hint"]
    assert reply["next"]


@pytest.mark.parametrize(("argv", "message"), [([], "No command was given."), ([""], "There is no command named ''.")])
def test_an_empty_command_is_named_as_given(capsys, argv, message):
    _, reply = run(capsys, *argv)
    assert reply["message"] == message


@pytest.mark.parametrize("words", list(COMMANDS))
def test_every_command_refuses_an_unknown_flag(capsys, words):
    code, reply = run(capsys, *words, "--no-such-flag")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "--no-such-flag" in reply["message"]


def interrupted(args: list[str]) -> dict[str, object]:
    raise KeyboardInterrupt


def test_an_interrupt_prints_no_traceback(capsys, monkeypatch):
    register(monkeypatch, Command("test", "wait", "waits", interrupted))
    assert main(["test", "wait"]) == 130
    captured = capsys.readouterr()
    assert not captured.out
    assert not captured.err


def test_fields_that_cannot_be_written_as_json_are_an_internal_error(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "object", "answers an object", lambda args: {"value": object()}))

    code, reply = run(capsys, "test", "object")

    assert code == 1
    assert reply["error"] == "internal"
    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    assert "TypeError" in saved.read_text()


EVERY_COMMAND = [{"command": c.spelling, "about": c.about} for c in COMMANDS.values()]


@pytest.mark.parametrize("argv", [["status", "show"], ["status", "nope"], []])
def test_status_show_and_an_unknown_command_name_every_command_as_next(capsys, argv):
    _, reply = run(capsys, *argv)
    assert reply["next"] == EVERY_COMMAND


def partial(args: list[str]) -> Partial:
    return Partial({"faulty": {"D001": "x"}}, "Repair it.")


@pytest.mark.parametrize(
    ("argv", "status"),
    [
        (["unit", "schema"], "ok"),
        (["unit", "schema", "--no-such-flag"], "failed"),
        (["test", "partial"], "partial"),
    ],
)
def test_any_other_reply_names_only_status_show_as_next(capsys, monkeypatch, argv, status):
    register(monkeypatch, Command("test", "partial", "answers partial", partial))
    _, reply = run(capsys, *argv)
    assert reply["status"] == status
    assert [action["command"] for action in reply["next"]] == ["blueprint status show"]
