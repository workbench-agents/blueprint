import re
from pathlib import Path


def frontmatter(skill: Path) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---\n", skill.read_text(encoding="utf-8"), re.DOTALL)
    assert match
    return dict(line.split(": ", 1) for line in match.group(1).splitlines())


def commands_named(text: str) -> set[tuple[str, str]]:
    """The noun and verb of each blueprint command the text names."""
    return set(re.findall(r"blueprint ([a-z]+) ([a-z]+)", text))


def shown_by_the_pin(skill: Path) -> bool:
    """Whether the skill holds nothing but how to get its text from the release the repository pins."""
    _, _, body = skill.read_text(encoding="utf-8").partition("\n---\n")
    return commands_named(body) == {("guide", "show")} and f"`blueprint guide show {skill.parent.name}`" in body
