import re
from pathlib import Path

from blueprint.cli.index import COMMANDS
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
    assert {("links", "check"), ("unit", "link"), ("unit", "revise")} <= named
    assert named <= set(COMMANDS)


def test_only_a_unit_in_step_is_linked():
    rows = re.findall(r"^\| `([a-z ]+)` \|.*\| (yes|no) \|$", SKILL.read_text(encoding="utf-8"), re.MULTILINE)
    assert dict(rows) == {"conflict": "no", "revise": "no", "not built": "no", "in step": "yes", "not code": "no"}
