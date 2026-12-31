import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from blueprint.cli import crash
from blueprint.cli.crash import short_path
from blueprint.cli.main import BUG_FORM, main
from blueprint.shared.command import Command
from blueprint.status import release as status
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


def test_after_a_crash_the_user_is_told_and_no_command_is_next(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    _, reply = run(capsys, "test", "crash")

    assert "Tell the user" in reply["hint"]
    assert "Do not retry" in reply["hint"]
    assert reply["next"] == []


def test_the_bug_form_is_one_blueprints_repository_has():
    address, _, template = BUG_FORM.partition("/issues/new?template=")
    assert address == "https://github.com/workbench-agents/blueprint"
    form = Path(__file__).parents[5] / ".github" / "ISSUE_TEMPLATE" / template
    assert "\nname: Bug report\n" in f"\n{form.read_text()}"


@pytest.mark.parametrize("state_home", [None, ""])
def test_the_report_is_saved_in_the_home_folder_when_no_state_folder_is_set(capsys, monkeypatch, tmp_path, state_home):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    if state_home is not None:
        monkeypatch.setenv("XDG_STATE_HOME", state_home)
    monkeypatch.setenv("HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))

    _, reply = run(capsys, "test", "crash")

    [saved] = (tmp_path / ".local" / "state" / "blueprint" / "crashes").iterdir()
    assert str(saved) in reply["hint"]


@pytest.mark.parametrize(
    "second",
    [
        (datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC), 2),
        (datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC), 1),
        (datetime(2026, 1, 1, 12, 1, 0, tzinfo=UTC), 1),
        (datetime(2026, 1, 1, 13, 0, 0, tzinfo=UTC), 1),
        (datetime(2026, 1, 2, 12, 0, 0, tzinfo=UTC), 1),
        (datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC), 1),
        (datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC), 1),
    ],
)
def test_a_later_crash_leaves_the_report_of_an_earlier_one(capsys, monkeypatch, tmp_path, second):
    # Another process in the same second, and the same process number a second, a minute, an hour, a day, a month and a
    # year later.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))
    for at, process in ((datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC), 1), second):
        clock = SimpleNamespace(now=lambda _, now=at: now)
        monkeypatch.setattr(crash, "datetime", clock)
        monkeypatch.setattr(crash.os, "getpid", lambda process=process: process)
        run(capsys, "test", "crash")
    assert len(list((tmp_path / "blueprint" / "crashes").iterdir())) == 2


def test_the_report_says_when_on_what_and_where_it_crashed(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))
    before = datetime.now(UTC).replace(microsecond=0)

    run(capsys, "test", "crash")

    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    report = saved.read_text()
    [time] = [line.removeprefix("time: ") for line in report.splitlines() if line.startswith("time: ")]
    assert before <= datetime.fromisoformat(time) <= datetime.now(UTC)
    assert f"\npython: {platform.python_version()} on {platform.platform()}\n" in report
    assert ", in crashing\n" in report, "the function that failed, not only those that called it"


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


def test_a_crash_whose_details_cannot_be_saved_prints_no_traceback(capsys, monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "file"))
    register(monkeypatch, Command("test", "crash", "crashes", crashing))
    assert main(["test", "crash"]) == 1
    captured = capsys.readouterr()
    assert "could not be saved" in captured.out
    assert not captured.err


def test_a_crash_still_answers_when_there_is_no_home_folder_to_save_in(capsys, monkeypatch):
    def no_home() -> Path:
        # As Python raises it for a user with no entry in the system's list and no HOME, usual in a container.
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", no_home)
    register(monkeypatch, Command("test", "crash", "crashes", crashing))
    code, reply = run(capsys, "test", "crash")
    assert (code, reply["error"]) == (1, "internal")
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
