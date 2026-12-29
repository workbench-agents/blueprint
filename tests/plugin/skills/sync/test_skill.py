from pathlib import Path

from tests.plugin.skills.support import frontmatter, shown_by_the_pin

SKILL = Path(__file__).parents[4] / "plugin" / "skills" / "sync" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_says_when_to_use_it():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert "blueprint links check` reports stale units" in fields["description"]
    # Claude Code cuts a skill's description in its listing past this length.
    assert len(fields["description"]) <= 1536


def test_its_text_is_the_pinned_releases():
    assert shown_by_the_pin(SKILL)
