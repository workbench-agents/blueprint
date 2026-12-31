import json
import tomllib
from pathlib import Path

import pytest

MANIFEST = Path(__file__).parents[5] / "plugin" / ".claude-plugin" / "plugin.json"
OWN = json.loads(MANIFEST.read_text())["version"]


def test_setup_pins_the_repository_to_the_release_that_runs_it(repo, cli):
    code, reply = cli("repo", "setup")

    assert code == 0, reply
    path = repo / ".workbench.toml"
    assert reply["file"] == str(path)
    assert reply["version"] == OWN
    assert reply["written"] is True
    assert tomllib.loads(path.read_text()) == {"blueprint": {"version": OWN}}


def test_setup_from_a_folder_inside_the_repository_pins_its_root(repo, cli, monkeypatch):
    (repo / "deep" / "er").mkdir(parents=True)
    monkeypatch.chdir(repo / "deep" / "er")

    code, reply = cli("repo", "setup")

    assert code == 0, reply
    assert reply["file"] == str(repo / ".workbench.toml")


def test_a_repeat_changes_nothing(repo, cli):
    cli("repo", "setup")
    path = repo / ".workbench.toml"
    path.write_text(path.read_text() + "# the user's own note\n")
    before = path.read_text()

    code, reply = cli("repo", "setup")

    assert code == 0, reply
    assert reply["written"] is False
    assert path.read_text() == before
    assert sorted(p.name for p in repo.iterdir()) == [".git", ".workbench.toml"]


def test_a_repeat_names_the_file_and_the_version_as_the_first_did(repo, cli):
    _, first = cli("repo", "setup")
    assert cli("repo", "setup") == (0, first | {"written": False})


def test_setup_keeps_the_files_link_and_mode(repo, cli):
    real = repo / "settings.toml"
    real.write_text('[level]\nversion = "2.0.0"\n')
    real.chmod(0o600)
    (repo / ".workbench.toml").symlink_to(real)

    code, reply = cli("repo", "setup")

    assert code == 0, reply
    assert (repo / ".workbench.toml").is_symlink()
    assert tomllib.loads(real.read_text())["blueprint"] == {"version": OWN}
    assert real.stat().st_mode & 0o777 == 0o600


def test_a_pin_to_another_release_is_a_conflict_and_is_kept(repo, cli):
    path = repo / ".workbench.toml"
    path.write_text('[blueprint]\nversion = "0.0.1"\n')

    code, reply = cli("repo", "setup")

    assert code == 1
    assert reply["error"] == "conflict"
    assert "pins Blueprint 0.0.1" in reply["message"]
    assert f'version = "{OWN}"' in reply["hint"]
    assert path.read_text() == '[blueprint]\nversion = "0.0.1"\n'


OTHERS = """# shared by the tools
[caliper]
version = "1.0.0"  # caliper's own

[level]
version = '2.0.0'
"""


@pytest.mark.parametrize("end", ["\n", "\r\n"])
@pytest.mark.parametrize("text", [OTHERS, OTHERS.rstrip("\n"), OTHERS + '# "[blueprint]"\n'])
def test_setup_adds_its_section_to_a_file_other_tools_share_and_changes_nothing_else(repo, cli, text, end):
    path = repo / ".workbench.toml"
    before = text.replace("\n", end).encode()
    path.write_bytes(before)

    code, reply = cli("repo", "setup")

    assert code == 0, reply
    assert reply["written"] is True
    after = path.read_bytes()
    assert after.startswith(before)
    assert b"\r" not in after.replace(b"\r\n", b"")
    assert (b"\r\n" in after) == (end == "\r\n")
    assert end == "\n" or after.count(b"\n") == after.count(b"\r\n")
    assert tomllib.loads(after.decode()) == {
        "caliper": {"version": "1.0.0"},
        "level": {"version": "2.0.0"},
        "blueprint": {"version": OWN},
    }


def test_setup_keeps_the_blank_lines_a_file_ends_in(repo, cli):
    path = repo / ".workbench.toml"
    path.write_text(OTHERS + "\n\n")
    assert cli("repo", "setup")[0] == 0
    assert path.read_text().startswith(OTHERS + "\n\n")


@pytest.mark.parametrize(
    ("text", "says"),
    [
        (b"not toml [", "is not valid TOML"),
        (b"[caliper\n", "is not valid TOML"),  # another tool's section, but the whole file cannot be read
        (b"\xff\xfe", "is not UTF-8"),
        (b'[blueprint]\nversion = "1.2"\n', "[blueprint] in"),
        (b"[blueprint]\nversion = 1\n", "[blueprint] in"),
        (b"[blueprint]\n", "[blueprint] in"),
        (b"blueprint = 1\n", "[blueprint] in"),
        (b'blueprint = { version = "1.2.3" }\n', "[blueprint] in"),  # valid, but the launcher's shell cannot read it
        (b'[blueprint]\nversion = "1.2.3"\nextra = true\n', "[blueprint] in"),
        (b'[blueprint]\nversion = "1.2.3"\n[blueprint.x]\ny = 1\n', "[blueprint] in"),
    ],
)
def test_a_settings_file_that_cannot_be_read_stops_every_command_and_is_named(repo, cli, text, says):
    path = repo / ".workbench.toml"
    path.write_bytes(text)

    for command in (("repo", "setup"), ("record", "validate"), ("status", "show")):
        code, reply = cli(*command)

        assert code == 1
        assert reply["error"] == "environment"
        assert says in reply["message"]
        assert str(path) in reply["message"]
    assert path.read_bytes() == text


@pytest.mark.parametrize(
    ("version", "says"),
    [("0.0.1", "in a PR of its own"), ("1.2", 'on a line that starts version = "x.y.z"')],
)
def test_the_hint_says_how_a_pin_is_moved_and_which_form_it_must_have(repo, cli, version, says):
    (repo / ".workbench.toml").write_text(f'[blueprint]\nversion = "{version}"\n')

    _, reply = cli("repo", "setup")

    assert says in reply["hint"]


def test_the_hint_gives_the_whole_form_of_a_pin(repo, cli):
    (repo / ".workbench.toml").write_text("[blueprint]\n")
    hint = cli("repo", "setup")[1]["hint"]
    form = ("the header [blueprint] must be on a line of its own", "one key below it", 'version = "x.y.z"')
    assert [
        part
        for part in (*form, "nothing else but the tables [blueprint.coverage] and [blueprint.verify]")
        if part not in hint
    ] == []


@pytest.mark.parametrize("table", ["coverage", "verify"])
def test_the_table_of_another_command_stands_beside_the_pin_and_stops_none(repo, cli, table):
    # What it holds is for the command that reads it alone to refuse.
    path = repo / ".workbench.toml"
    path.write_text(f'[blueprint]\nversion = "{OWN}"\n\n[blueprint.{table}]\nwrong = 1\n')

    code, reply = cli("repo", "setup")

    assert (code, reply["written"]) == (0, False), reply


def test_outside_a_git_repository_nothing_is_written(tmp_path, cli, monkeypatch):
    monkeypatch.chdir(tmp_path)

    code, reply = cli("repo", "setup")

    assert code == 1
    assert reply["error"] == "environment"
    assert list(tmp_path.iterdir()) == []


def test_unexpected_arguments_are_invalid_input(repo, cli):
    code, reply = cli("repo", "setup", "extra")

    assert code == 1
    assert reply["error"] == "invalid_input"
    assert not (repo / ".workbench.toml").exists()
