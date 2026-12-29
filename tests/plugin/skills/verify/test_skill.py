from pathlib import Path

from blueprint.cli.index import COMMANDS
from blueprint.verify.model import Mark, Verdict
from tests.plugin.skills.support import commands_named, frontmatter

SKILLS = Path(__file__).parents[4] / "plugin" / "skills"
SKILL = SKILLS / "verify" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_runs_in_a_context_of_its_own():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert fields["context"] == "fork"
    # Claude Code cuts a skill's description in its listing past this length.
    assert len(fields["description"]) <= 1536


def test_every_command_the_skill_names_exists():
    named = commands_named(SKILL)
    assert {("verify", "schema"), ("verify", "show"), ("verify", "judge")} <= named
    assert named <= set(COMMANDS)


def test_the_skill_repeats_no_list_the_cli_holds():
    # The words of a judgement and what they mean come from `verify schema` (verify:D004), so they have one home.
    text = SKILL.read_text(encoding="utf-8")
    words = [*Mark, *Verdict]
    assert [word for word in words if f"`{word.value}`" in text] == []
    assert [word for word in words if word.about in text] == []


def test_the_skill_sync_starts_it_by_the_name_the_plugin_gives_it():
    assert "`blueprint:verify`" in (SKILLS / "sync" / "SKILL.md").read_text(encoding="utf-8")
