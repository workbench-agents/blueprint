import json
import re
from pathlib import Path

from blueprint.cli.index import COMMANDS
from blueprint.cli.main import main
from tests.plugin.skills.support import commands_named, frontmatter

SKILL = Path(__file__).parents[4] / "plugin" / "skills" / "init" / "SKILL.md"


def test_the_skill_is_named_after_its_folder_and_says_when_to_use_it():
    fields = frontmatter(SKILL)
    assert fields["name"] == SKILL.parent.name
    assert "blueprint tree init" in fields["description"]
    assert len(fields["description"]) <= 1536  # Claude Code cuts a longer one in its listing


def test_every_command_the_skill_names_exists():
    named = commands_named(SKILL.read_text(encoding="utf-8"))
    assert {("tree", "init"), ("record", "create"), ("record", "validate"), ("record", "schema")} <= named
    assert named <= set(COMMANDS)


def test_the_skill_asks_about_the_badges_and_adds_none_on_a_no():
    text = SKILL.read_text(encoding="utf-8")
    _, _, step = text.partition("\n## 5. The badges\n")
    assert "ask whether the user wants" in step
    assert "`/blueprint:badges`" in step
    assert "On a no, add nothing" in step


def test_the_skill_asks_about_the_check_and_adds_none_on_a_no():
    text = SKILL.read_text(encoding="utf-8")
    _, _, rest = text.partition("\n## 6. The check on GitHub\n")
    step = rest.partition("\n## ")[0]
    assert "ask the user whether to add a check" in step
    assert "red from the first link until then" in step
    assert "On a yes, run `blueprint ci setup`" in step
    assert "On a no, add nothing" in step


def examples() -> list[tuple[list[str], dict]]:
    """Each command the skill shows with JSON on standard input, with that JSON."""
    text = SKILL.read_text(encoding="utf-8")
    found = re.findall(r"blueprint ([a-z]+ [a-z]+(?: --[a-z]+ [a-z-]+)?) <<'EOF'\n(.*?)\nEOF", text, re.DOTALL)
    return [(command.split(), json.loads(body)) for command, body in found]


def test_the_skills_examples_set_up_a_valid_tree_in_an_empty_repository(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    steps = examples()
    assert [argv[:2] for argv, _ in steps] == [["tree", "init"], ["record", "create"]]
    for argv, body in steps:
        monkeypatch.setattr("sys.stdin.read", lambda body=body: json.dumps(body))
        assert main(argv) == 0, capsys.readouterr().out
    capsys.readouterr()
    assert main(["record", "validate"]) == 0
    reply = json.loads(capsys.readouterr().out)
    assert reply["valid"] is True
    assert reply["checked"] == len(steps)


def test_an_empty_repository_has_no_records_to_check(tmp_path, monkeypatch, capsys):
    # The skill's first step reads `checked` to tell a set-up repository from a new one.
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)

    assert main(["record", "validate"]) == 0
    assert json.loads(capsys.readouterr().out)["checked"] == 0
