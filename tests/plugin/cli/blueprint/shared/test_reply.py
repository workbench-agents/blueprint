import math

import pytest

from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, Partial, RefusalError, Status
from tests.plugin.cli.blueprint.support import FAILURE_KEYS, register, run


def refusing(code: ErrorCode) -> Command:
    def raise_it(args: list[str]) -> dict[str, object]:
        raise RefusalError(code, "what happened", "what to do instead")

    return Command("test", "refuse", "refuses", raise_it)


def test_the_statuses_are_the_fixed_list():
    assert [s.value for s in Status] == ["ok", "partial", "failed"]


def test_status_is_the_first_name_of_every_reply(capsys, monkeypatch):
    register(monkeypatch, Command("test", "fine", "answers", lambda args: {"value": 1}))
    register(
        monkeypatch,
        Command("test", "part", "answers in part", lambda args: Partial({"faulty": {"D001": {}}}, "Repair.")),
    )
    register(monkeypatch, refusing(ErrorCode.CONFLICT))
    for verb, status, code in (("fine", "ok", 0), ("part", "partial", 0), ("refuse", "failed", 1)):
        exit_code, reply = run(capsys, "test", verb)
        assert (exit_code, next(iter(reply)), reply["status"]) == (code, "status", status)
        assert "ok" not in reply


def test_a_partial_reply_is_the_fields_with_a_hint_and_exits_zero(capsys, monkeypatch):
    fields: dict[str, object] = {"value": 1, "faulty": {"D001": {"problems": "why: too long"}}}
    register(monkeypatch, Command("test", "part", "answers in part", lambda args: Partial(fields, "Repair D001.")))

    code, reply = run(capsys, "test", "part")

    assert code == 0
    assert set(reply) == {"status", "value", "faulty", "hint", "next"}
    assert reply["hint"] == "Repair D001."
    assert reply["next"]


@pytest.mark.parametrize(
    "answer",
    [
        # An ok reply never names a faulty file: the caller would have to notice the field.
        lambda args: {"faulty": {"D001": {}}},
        lambda args: {"faulty_outline": {}},
        lambda args: {"faulty_links": {"D001": {}}},
        # A partial reply says what is faulty and what to do about it.
        lambda args: Partial({"value": 1}, "Repair."),
        lambda args: Partial({"faulty": {}, "faulty_outline": {}, "faulty_links": {}}, "Repair."),
        lambda args: Partial({"faulty": {"D001": {}}}, ""),
        lambda args: Partial({"faulty": {"D001": {}}, "hint": "x"}, "Repair."),
    ],
)
def test_a_reply_whose_status_and_fields_disagree_is_an_internal_error(capsys, monkeypatch, tmp_path, answer):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "clash", "clashes", answer))

    code, reply = run(capsys, "test", "clash")

    assert (code, reply["status"], reply["error"]) == (1, "failed", "internal")


def test_the_error_codes_are_the_fixed_list():
    assert [c.value for c in ErrorCode] == [
        "invalid_input",
        "unknown_command",
        "not_allowed_now",
        "not_found",
        "conflict",
        "environment",
        "internal",
    ]


@pytest.mark.parametrize("code", [c for c in ErrorCode if c is not ErrorCode.INTERNAL])
def test_every_refusal_code_uses_the_failure_envelope(capsys, monkeypatch, code):
    register(monkeypatch, refusing(code))
    exit_code, reply = run(capsys, "test", "refuse")
    assert exit_code == 1
    assert set(reply) == FAILURE_KEYS
    assert reply["status"] == "failed"
    assert reply["error"] == code.value
    assert reply["message"] == "what happened"
    assert reply["hint"] == "what to do instead"


@pytest.mark.parametrize("name", ["status", "ok", "error", "message", "hint", "next"])
def test_a_command_cannot_overwrite_the_envelope(capsys, monkeypatch, tmp_path, name):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "clash", "clashes", lambda args: {name: 1}))

    code, reply = run(capsys, "test", "clash")

    assert code == 1
    assert reply["error"] == "internal"


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, [{"deep": math.nan}]])
def test_a_reply_that_would_not_be_strict_json_is_an_internal_error(capsys, monkeypatch, tmp_path, value):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    register(monkeypatch, Command("test", "nan", "answers NaN", lambda args: {"value": value}))

    code, reply = run(capsys, "test", "nan")

    assert code == 1
    assert set(reply) == FAILURE_KEYS
    assert reply["error"] == "internal"
    [saved] = (tmp_path / "blueprint" / "crashes").iterdir()
    assert str(saved) in reply["hint"]
    assert "\nValueError\n" in saved.read_text()
