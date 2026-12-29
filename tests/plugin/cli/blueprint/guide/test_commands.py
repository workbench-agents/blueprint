import re
import textwrap
import tomllib
from pathlib import Path

import pytest

from blueprint.cli.index import COMMANDS
from blueprint.coverage.settings import Settings
from blueprint.guide import commands
from blueprint.guide.commands import Guide
from blueprint.links.impact import HighImpact
from blueprint.sync import model as sync
from blueprint.verify import model as verify
from tests.plugin.skills.support import commands_named


GUIDES = Path(commands.__file__).parent


@pytest.fixture
def text(cli):
    def read(name: str) -> str:
        code, reply = cli("guide", "show", name)
        assert code == 0, reply
        return reply["text"]

    return read


@pytest.mark.parametrize("name", Guide)
def test_a_guide_is_shown_and_every_command_it_names_exists(text, name):
    assert text(name) == (GUIDES / f"{name}.md").read_text(encoding="utf-8")
    assert commands_named(text(name)) <= set(COMMANDS)


@pytest.mark.parametrize("argv", [["init"], ["../records"], []])
def test_a_name_that_is_no_guide_is_refused(cli, argv):
    code, reply = cli("guide", "show", *argv)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "records" in reply["hint"]


def test_an_extra_argument_is_refused(cli):
    assert cli("guide", "show", "records", "sync")[1]["error"] == "invalid_input"


def test_every_command_that_changes_a_record_is_in_the_guide_to_records(text):
    writes = {("tree", "init"), ("record", "create"), ("unit", "create"), ("unit", "revise"), ("outline", "revise")}
    assert writes <= commands_named(text("records"))


def test_the_guides_to_sync_and_verify_name_the_commands_they_run_on(text):
    assert {("links", "check"), ("sync", "schema"), ("sync", "judge"), ("unit", "revise")} <= commands_named(
        text("sync")
    )
    assert {("verify", "schema"), ("verify", "show"), ("verify", "judge")} <= commands_named(text("verify"))
    # The skill sync starts verify by the name the plugin gives it.
    assert "`blueprint:verify`" in text("sync")


def test_the_guide_to_badges_names_the_commands_it_runs_on_and_a_table_coverage_takes(text):
    assert {("badge", "show"), ("badge", "setup"), ("coverage", "show")} <= commands_named(text("badges"))
    (table,) = re.findall(r"```toml\n(.*?)```", text("badges"), re.DOTALL)
    assert Settings.model_validate(tomllib.loads(textwrap.dedent(table))["blueprint"]["coverage"]).tests == ["tests"]


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("sync", [*sync.Mark, *sync.Verdict, *sync.Confidence, *sync.Action, *HighImpact]),
        ("verify", [*verify.Mark, *verify.Verdict]),
    ],
)
def test_a_guide_repeats_no_list_the_cli_holds(text, name, words):
    # The words of a judgement and what they mean come from `sync schema` (sync:D020) and `verify schema` (verify:D004),
    # so they have one home.
    assert [word for word in words if f"`{word.value}`" in text(name)] == []
    assert [word for word in words if word.about in text(name)] == []
