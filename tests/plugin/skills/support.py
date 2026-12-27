import re
from pathlib import Path


def frontmatter(skill: Path) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---\n", skill.read_text(encoding="utf-8"), re.DOTALL)
    assert match
    return dict(line.split(": ", 1) for line in match.group(1).splitlines())


def commands_named(skill: Path) -> set[tuple[str, str]]:
    """The noun and verb of each blueprint command the skill's text names."""
    return set(re.findall(r"blueprint ([a-z]+) ([a-z]+)", skill.read_text(encoding="utf-8")))
