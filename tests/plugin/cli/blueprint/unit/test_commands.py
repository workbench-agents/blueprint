import pytest

from blueprint.unit.model import UNIT_NUMBER_SHAPE
from tests.plugin.cli.blueprint.support import (
    UNIT,
)
from tests.plugin.cli.blueprint.unit.support import ANCHORED, titled


@pytest.mark.parametrize("verb", ["revise", "link"])
@pytest.mark.parametrize("flags", [[], ["--unit", "D1"], ["--unit", "D001.01"], ["--unit", "../record"]])
def test_a_missing_or_malformed_unit_number_is_refused(auth, cli, flags, verb):
    code, reply = cli("unit", verb, "auth", *flags, stdin=UNIT)
    assert code == 1
    assert reply["error"] == "invalid_input"
    if flags:
        assert reply["hint"] == f"A unit number is {UNIT_NUMBER_SHAPE}."


def test_a_unit_number_that_holds_its_parents_is_refused(auth, cli):
    code, reply = cli("unit", "revise", "auth", "--unit", "D001.1", stdin=UNIT)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert reply["hint"] == f"A unit number is {UNIT_NUMBER_SHAPE}."


@pytest.mark.parametrize("verb", ["create", "revise", "link"])
@pytest.mark.parametrize("name", ["../auth", "Auth", "a/b", ".git", "a" * 41])
def test_a_malformed_record_name_is_refused(repo, cli, verb, name):
    flag = ["--kind", "D"] if verb == "create" else ["--unit", "D001"]
    code, reply = cli("unit", verb, name, *flag, stdin=UNIT)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "short name" in reply["hint"]


@pytest.mark.parametrize("verb", ["create", "revise", "link"])
def test_a_unit_of_a_record_that_does_not_exist_is_not_found(repo, cli, verb):
    flag = ["--kind", "D"] if verb == "create" else ["--unit", "D001"]
    code, reply = cli("unit", verb, "billing", *flag, stdin=ANCHORED if verb == "link" else UNIT)
    assert (code, reply["error"]) == (1, "not_found")
    assert not (repo / "blueprint" / "billing").exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["unit", "schema", "auth"],
        ["unit", "create", "auth", "--kind", "D", "extra"],
        ["unit", "revise", "auth", "--unit", "D001", "extra"],
        ["unit", "link", "auth", "--unit", "D001", "extra"],
    ],
)
def test_an_extra_argument_is_refused(auth, cli, argv):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code, reply = cli(*argv, stdin=titled("other"))
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "Unexpected argument" in reply["message"]
