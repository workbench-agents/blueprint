import re
import sys

import pytest

from blueprint.cli.index import COMMANDS
from blueprint.cli.main import main
from blueprint.shared.args import Usage
from blueprint.shared.command import Command
from blueprint.status.release import version
from tests.plugin.cli.blueprint.support import AUTH, COUNTERS, FAILURE_KEYS, add_unit, edit_record, register, run


@pytest.mark.parametrize(
    "argv",
    [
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


def test_a_shortened_verb_is_an_unknown_command(capsys):
    assert run(capsys, "record", "sho", "auth")[1]["error"] == "unknown_command"


def test_an_empty_command_is_named_as_given(capsys):
    _, reply = run(capsys, "")
    assert reply["message"] == "There is no command named ''."


@pytest.mark.parametrize("argv", [[], ["--help"]])
def test_help_and_no_command_list_every_command(capsys, argv):
    code, reply = run(capsys, *argv)
    assert code == 0
    assert reply["status"] == "ok"
    assert reply["version"] == version()
    assert [usage.replace(",", "").split()[1:3] for usage in reply["commands"]] == [list(words) for words in COMMANDS]


def test_help_after_a_noun_lists_its_commands(capsys):
    code, reply = run(capsys, "coverage", "--help")
    assert code == 0
    assert reply["commands"] == ["blueprint coverage show", "blueprint coverage gaps [--since <commit>]"]


@pytest.mark.parametrize("words", list(COMMANDS))
def test_help_after_a_command_gives_its_usage_and_does_nothing(capsys, monkeypatch, tmp_path, words):
    monkeypatch.chdir(tmp_path)  # outside any repository
    code, reply = run(capsys, *words, "--help")
    assert code == 0
    [usage] = reply["commands"]
    assert usage.startswith(f"blueprint {' '.join(words)}")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("argv", [[], ["--help"], ["record", "show", "--help"]])
def test_help_is_given_where_the_settings_file_stops_every_command(repo, cli, argv):
    (repo / ".workbench.toml").write_text("not toml")
    assert cli("status", "show")[1]["error"] == "environment"
    code, reply = cli(*argv)
    assert code == 0, reply


@pytest.mark.parametrize("words", [["nope"], ["record", "nope"]])
def test_help_after_an_unknown_command_is_refused(capsys, words):
    code, reply = run(capsys, *words, "--help")
    assert code == 1
    assert reply["error"] == "unknown_command"


def test_help_after_arguments_gives_the_usage_too(capsys):
    code, reply = run(capsys, "record", "remove", "auth", "--help")
    assert code == 0
    assert reply["commands"] == ["blueprint record remove <short_name>"]


def test_help_before_another_argument_is_an_unknown_flag(capsys):
    code, reply = run(capsys, "record", "show", "--help", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "--help" in reply["message"]


def test_a_bad_pin_at_the_root_stops_a_command_run_in_a_folder_below_it(repo, cli, monkeypatch):
    (repo / ".workbench.toml").write_text('[blueprint]\nversion = "1.2.3"\nother = 1\n')
    below = repo / "src"
    below.mkdir()
    monkeypatch.chdir(below)
    code, reply = cli("status", "show")
    assert (code, reply["error"]) == (1, "environment")
    assert str(repo / ".workbench.toml") in reply["message"]


def test_a_command_stopped_by_the_settings_file_has_written_nothing(repo, cli):
    (repo / ".workbench.toml").write_text("not toml")
    code, reply = cli("tree", "init", stdin=AUTH)
    assert (code, reply["error"]) == (1, "environment")
    assert not (repo / "blueprint").exists()


def test_every_flag_a_command_takes_is_in_its_usage():
    usages = [
        value
        for module in {sys.modules[command.run.__module__] for command in COMMANDS.values()}
        for value in vars(module).values()
        if isinstance(value, Usage)
    ]
    assert {" ".join(words) for words in COMMANDS} == {" ".join(usage.text.split()[1:3]).strip(",") for usage in usages}
    for usage in usages:
        assert set(re.findall(r"--([a-z-]+)", usage.text)) == usage.lists | usage.singles | usage.switches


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


def fields_of(schema: object) -> list[tuple[str, dict]]:
    # Every field of the schema, those of the objects inside it too.
    if isinstance(schema, list):
        return [field for part in schema for field in fields_of(part)]
    if not isinstance(schema, dict):
        return []
    return [*schema.get("properties", {}).items(), *(field for part in schema.values() for field in fields_of(part))]


@pytest.mark.parametrize("noun", [noun for noun, verb in COMMANDS if verb == "schema"])
def test_every_field_of_a_schema_has_a_type_and_a_description(capsys, noun):
    _, reply = run(capsys, noun, "schema")
    fields = fields_of([reply["schema"], reply.get("link_schema")])
    assert fields
    assert [name for name, field in fields if not field.get("description")] == []
    assert [name for name, field in fields if not {"type", "$ref", "anyOf"} & set(field)] == []


def test_a_settings_file_that_cannot_be_read_is_named_and_not_a_crash(repo, capsys):
    settings = repo / ".workbench.toml"
    settings.mkdir()

    _, reply = run(capsys, "status", "show")

    assert reply["error"] == "environment"
    assert str(settings) in reply["message"]


EVERY_COMMAND = [{"command": c.spelling, "about": c.about} for c in COMMANDS.values()]


@pytest.mark.parametrize("argv", [["status", "show"], ["status", "nope"]])
def test_status_show_and_an_unknown_command_name_every_command_as_next(capsys, argv):
    _, reply = run(capsys, *argv)
    assert reply["next"] == EVERY_COMMAND


@pytest.mark.parametrize(
    ("argv", "status"), [(["unit", "schema"], "ok"), (["unit", "schema", "--no-such-flag"], "failed"), ([], "ok")]
)
def test_any_other_reply_names_only_status_show_as_next(capsys, argv, status):
    _, reply = run(capsys, *argv)
    assert reply["status"] == status
    assert [action["command"] for action in reply["next"]] == ["blueprint status show"]


@pytest.mark.parametrize(
    ("argv", "told"),
    [
        (["record", "remove", "../auth"], "short name"),
        (["unit", "remove", "../auth", "--unit", "D001"], "short name"),
        (["verify", "show", "../auth"], "short name"),
        (["verify", "show", "auth", "--unit", "../record"], "Not a unit number: ../record."),
        (["record", "show", "auth", "--unit", "D001", "--unit", "../record"], "Not a unit number: ../record."),
        (["sync", "judge", "../auth:D001"], "units.0.unit: "),
        (["sync", "judge", "auth:D001/x"], "units.0.unit: "),
        (["verify", "judge", "../auth:D001"], "units.0.unit: "),
        (["verify", "judge", "auth:D001/x"], "units.0.unit: "),
    ],
)
def test_a_command_given_a_malformed_name_or_number_refuses_it(auth, cli, argv, told):
    # What judge takes is sent on standard input.
    judge = argv[1] == "judge"
    code, reply = cli(*argv[:2], stdin={"units": [{"unit": argv[2]}]}) if judge else cli(*argv)
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    assert told in reply["message"] + reply["hint"]


@pytest.mark.parametrize("command", [("record", "show"), ("unit", "remove"), ("verify", "show")])
@pytest.mark.parametrize("asked", [("--unit", "D007"), ("--unit", "D001", "--unit", "D007")])
def test_a_command_asked_for_a_unit_that_is_not_there_names_the_ones_that_are(repo, auth, cli, command, asked):
    add_unit(repo, "D001")
    edit_record(repo, next_number=COUNTERS | {"D": 2})
    code, reply = cli(*command, "auth", *asked)
    assert (code, reply["error"]) == (1, "not_found"), reply
    assert "D007" in reply["message"]
    assert "D001" in reply["hint"]
