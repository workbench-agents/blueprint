from pathlib import Path

from blueprint.cli.index import COMMANDS
from tests.plugin.skills.support import commands_named, frontmatter

SKILL = Path(__file__).parents[4] / "plugin" / "skills" / "records" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_says_when_to_use_it():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert "blueprint` command" in fields["description"]
    # Claude Code cuts a skill's description in its listing past this length.
    assert len(fields["description"]) <= 1536


def test_every_command_the_skill_names_exists():
    named = commands_named(SKILL)
    assert named
    assert named <= set(COMMANDS)


def test_every_command_that_changes_a_record_is_in_the_skill():
    named = commands_named(SKILL)
    writes = {("tree", "init"), ("record", "create"), ("unit", "create"), ("unit", "revise"), ("outline", "revise")}
    assert writes <= named
