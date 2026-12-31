import pytest

from blueprint.shared.args import Usage, parse
from tests.plugin.cli.blueprint.support import AUTH, UNIT


@pytest.mark.parametrize(
    "argv",
    [
        ["record", "show"],
        ["record", "show", "auth", "D001"],
        ["record", "show", "", "auth"],
        ["record", "show", "auth", "--unit"],
        ["record", "show", "auth", "--unit", "--unit"],
        ["record", "show", "auth", "--unit=D001"],
        ["record", "show", "auth", "-u", "D001"],
        ["record", "show", "auth", "--uni", "D001"],
        ["record", "show", "auth", "--format", "json", "--format", "text"],
        ["record", "show", "auth", "--format", "text", "--format", "text"],
        ["record", "show", "auth", "--format"],
        ["record", "show", "auth", "--format", "--unit", "D001"],
        ["record", "show", "auth", "--format=text"],
        ["record", "show", "auth", "--citations", "--citations"],
        ["record", "show", "auth", "--citations=yes"],
        ["record", "create", "--under", "auth", "auth"],
        ["record", "create", "--under", "auth", "--under", "auth"],
        ["record", "create", "--under"],
        ["record", "schema", "auth"],
        ["tree", "init", "auth"],
    ],
)
def test_arguments_have_one_spelling(repo, cli, argv):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli(*argv, stdin=AUTH)
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert f"Run it as: blueprint {argv[0]} {argv[1]}" in reply["hint"]


@pytest.mark.parametrize("argv", [["links", "show", "-x"], ["coverage", "gaps", "--since", "-x"]])
def test_a_short_flag_is_not_taken_for_a_name_or_for_a_value(repo, cli, argv):
    code, reply = cli(*argv)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert f"Run it as: blueprint {argv[0]} {argv[1]}" in reply["hint"]


def test_a_flag_that_takes_one_value_refuses_a_second(repo, cli):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("unit", "create", "auth", "--kind", "D", "--kind", "C", stdin=UNIT)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert reply["message"] == "--kind is given twice; it takes one value."
    assert not (repo / "blueprint" / "auth" / "D001.json").exists()


def test_a_positional_that_may_be_left_out_is_empty_when_it_is():
    usage = Usage("blueprint thing check [<name>]", positional="name", positional_optional=True)
    assert not parse([], usage).positional
    assert parse(["auth"], usage).positional == "auth"


def test_a_switch_takes_no_value_and_leaves_the_next_argument_alone():
    usage = Usage("x <name> [--all]", positional="name", switches=frozenset({"all"}))
    assert parse(["--all", "auth"], usage).switches == frozenset({"all"})
    assert parse(["--all", "auth"], usage).positional == "auth"
    assert parse(["auth"], usage).switches == frozenset()


def test_two_switches_are_both_taken(repo, cli):
    cli("tree", "init", stdin=AUTH)
    code, reply = cli("record", "show", "auth", "--citations", "--links")
    assert code == 0, reply
    assert {"citations", "links"} <= set(reply)
