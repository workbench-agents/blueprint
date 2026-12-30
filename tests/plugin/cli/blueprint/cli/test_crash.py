import json

import pytest
from pydantic import BaseModel

from blueprint.cli.crash import short_path
from blueprint.cli.main import BUG_FORM, main
from blueprint.shared.command import Command
from blueprint.status import commands as status
from tests.plugin.cli.blueprint.support import FAILURE_KEYS, parse_reply, register, run


def crashing(args: list[str]) -> dict[str, object]:
    raise ZeroDivisionError("secret detail")


def test_a_crash_is_an_internal_error_with_the_details_in_a_file(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    code = main(["test", "crash", "arg"])
    captured = capsys.readouterr()
    reply = parse_reply(captured.out)

    assert code == 1
    assert set(reply) == FAILURE_KEYS
    assert reply["error"] == "internal"
    assert not captured.err
    assert "Traceback" not in captured.out
    assert "secret detail" not in captured.out
    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    assert saved.stat().st_mode & 0o077 == 0, "only the user can read the report"
    assert str(saved) in reply["hint"]
    report = saved.read_text()
    version = json.loads(status.PLUGIN_MANIFEST.read_text())["version"]
    assert f"\nblueprint: {version}\n" in report
    assert "\ncommand: blueprint test crash <value>\n" in report
    assert "\nZeroDivisionError\n" in report


def test_the_hint_of_a_crash_offers_to_file_a_bug_if_the_user_agrees(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    _, reply = run(capsys, "test", "crash")

    assert BUG_FORM in reply["hint"]
    assert "offer to file it" in reply["hint"]
    assert "only if they agree" in reply["hint"]


class Port(BaseModel):
    port: int


PROJECT_TEXT = "text of the project"


def crashing_on_input(args: list[str]) -> dict[str, object]:
    try:
        Port.model_validate({"port": PROJECT_TEXT})
    except ValueError as error:
        raise KeyError(args[0]) from error
    return {}


def test_the_report_holds_the_failure_and_nothing_of_the_project(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing_on_input))

    run(capsys, "test", "crash", "my-record", "--unit", "D001", "--name=alice", "--my note")

    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    report = saved.read_text()
    assert "\ncommand: blueprint test crash <value> --unit <value> <value> <value>\n" in report
    assert "\nValidationError\n" in report, "the first of two chained exceptions"
    assert "\nKeyError\n" in report
    assert 'File "blueprint/cli/main.py", line ' in report
    for text in (PROJECT_TEXT, "my-record", "D001", "alice", "my note", str(status.PLUGIN_MANIFEST.parents[2])):
        assert text not in report


def crashing_while_handling(args: list[str]) -> dict[str, object]:
    try:
        return crashing(args)
    except ZeroDivisionError:
        return {}["missing"]


def crashing_in_a_circle(args: list[str]) -> dict[str, object]:
    first, second = ZeroDivisionError(), KeyError()
    first.__cause__, second.__cause__ = second, first
    raise second


@pytest.mark.parametrize("crash", [crashing_while_handling, crashing_in_a_circle])
def test_the_report_names_each_chained_exception_once_the_first_one_first(capsys, monkeypatch, tmp_path, crash):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crash))

    _, reply = run(capsys, "test", "crash")

    assert reply["error"] == "internal"
    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    names = [line for line in saved.read_text().splitlines() if line in {"ZeroDivisionError", "KeyError"}]
    assert names == ["ZeroDivisionError", "KeyError"]


def test_a_file_outside_the_import_path_is_named_without_its_folder():
    assert short_path("/home/alice/project/tool.py") == "tool.py"


@pytest.mark.parametrize("manifest", [None, "not json", "{}", "[]"])
def test_a_crash_is_reported_when_the_release_is_not_known(capsys, monkeypatch, tmp_path, manifest):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv(status.RELEASE_VARIABLE, raising=False)
    path = tmp_path / "plugin.json"
    if manifest is not None:
        path.write_text(manifest)
    monkeypatch.setattr(status, "PLUGIN_MANIFEST", path)
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    _, reply = run(capsys, "test", "crash")

    assert reply["error"] == "internal"
    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    assert "\nblueprint: unknown\n" in saved.read_text()


def test_a_crash_still_answers_when_the_details_cannot_be_saved(capsys, monkeypatch, tmp_path):
    not_a_folder = tmp_path / "file"
    not_a_folder.write_text("")
    monkeypatch.setenv("XDG_STATE_HOME", str(not_a_folder))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    code, reply = run(capsys, "test", "crash")

    assert code == 1
    assert reply["error"] == "internal"
    assert "could not be saved" in reply["hint"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (PermissionError(13, "Permission denied", "/a/file"), "environment"),
        (OSError(9, "Bad file descriptor"), "internal"),
    ],
)
def test_an_error_of_a_file_is_a_refusal_when_it_names_the_file(capsys, monkeypatch, tmp_path, error, code):
    def failing(args: list[str]) -> dict[str, object]:
        raise error

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "read", "reads a file", failing))
    _, reply = run(capsys, "test", "read")
    assert reply["error"] == code
    assert ("/a/file" in reply["message"]) == (code == "environment")
