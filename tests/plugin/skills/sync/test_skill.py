from pathlib import Path

from blueprint.cli.index import COMMANDS
from blueprint.links.impact import HighImpact
from blueprint.sync.model import Action, Confidence, Mark, Verdict
from tests.plugin.skills.support import commands_named, frontmatter

SKILL = Path(__file__).parents[4] / "plugin" / "skills" / "sync" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_says_when_to_use_it():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert "blueprint links check` reports stale units" in fields["description"]
    # Claude Code cuts a skill's description in its listing past this length.
    assert len(fields["description"]) <= 1536


def test_every_command_the_skill_names_exists():
    named = commands_named(SKILL)
    assert {("links", "check"), ("sync", "schema"), ("sync", "judge"), ("unit", "revise")} <= named
    assert named <= set(COMMANDS)


def test_the_skill_repeats_no_list_the_cli_holds():
    # The words of a judgement and what they mean come from `sync schema` (sync:D020), so they have one home.
    text = SKILL.read_text(encoding="utf-8")
    words = [*Mark, *Verdict, *Confidence, *Action, *HighImpact]
    assert [word for word in words if f"`{word.value}`" in text] == []
    assert [word for word in words if word.about in text] == []
