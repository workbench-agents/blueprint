from pathlib import Path

from tests.plugin.skills.support import frontmatter, shown_by_the_pin

SKILLS = Path(__file__).parents[4] / "plugin" / "skills"
SKILL = SKILLS / "verify" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_runs_in_a_context_of_its_own():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert fields["context"] == "fork"
    # What it finds comes back to the session that started it, which waits for it.
    assert str(fields["background"]).lower() == "false"
    # Claude Code cuts a skill's description in its listing past this length.
    assert len(fields["description"]) <= 1536


def test_its_text_is_the_pinned_releases():
    assert shown_by_the_pin(SKILL)
    # What the user or another skill asks to verify reaches a skill only in its file.
    assert "$ARGUMENTS" in SKILL.read_text(encoding="utf-8")
