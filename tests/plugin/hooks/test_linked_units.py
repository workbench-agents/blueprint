import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[3] / "plugin" / "hooks" / "linked-units.sh"
UNIT = {"unit": "auth:D001", "title": 'Use "passwords"', "statement": "Users sign in\nwith a \\ and a \ttab: é."}


@pytest.fixture
def hook(tmp_path: Path) -> Path:
    # The hook in a plugin of its own, whose blueprint command answers with the file reply.json and notes what it was
    # asked, and where.
    plugin = tmp_path / "a plugin"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "bin").mkdir()
    shutil.copy(HOOK, plugin / "hooks")
    shutil.copytree(HOOK.parents[1] / "lib", plugin / "lib")
    launcher = plugin / "bin" / "blueprint"
    launcher.write_text(f'#!/bin/sh\necho "$(pwd -P) $*" >>"{tmp_path}/ran"\ncat "{tmp_path}/reply.json"\necho x >&2\n')
    launcher.chmod(0o755)
    answer(tmp_path, [UNIT])
    return plugin / "hooks" / HOOK.name


def answer(tmp_path: Path, units: list[dict]) -> None:
    (tmp_path / "reply.json").write_text(json.dumps({"status": "ok", "file": "x", "units": units, "next": []}))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "a repo"
    links = folder / "blueprint" / "auth" / ".links"
    links.mkdir(parents=True)
    (folder / ".git").mkdir()
    (folder / "src").mkdir()
    named = [{"file": "src/login.py"}, {"file": "src/other.py"}]
    (links / "D001.links.json").write_text(json.dumps({"anchors": named}, indent=2))
    return folder


def run(hook: Path, tmp_path: Path, event: str, **fields: object) -> str:
    # Claude Code writes its event with no space after a colon.
    text = json.dumps({"session_id": "s-1"} | fields, ensure_ascii=False, separators=(",", ":"))
    result = subprocess.run(
        [hook, event], check=False, cwd=tmp_path, input=text,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}, capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def note(hook: Path, tmp_path: Path, file: Path | str, **fields: object) -> str | None:
    # The file's text comes with a Write, and may itself hold what looks like the event.
    tool_input = {"content": '{"file_path": "/etc/hosts"}', "file_path": str(file)}
    printed = run(hook, tmp_path, "PreToolUse", tool_input=tool_input, **fields)
    if not printed:
        return None
    output = json.loads(printed)
    # Only a note: no decision, so nothing is blocked.
    assert set(output) == {"hookSpecificOutput"}
    assert set(output["hookSpecificOutput"]) == {"hookEventName", "additionalContext"}
    assert output["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    return output["hookSpecificOutput"]["additionalContext"]


def shown_files(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / ".cache" / "blueprint" / "shown").iterdir())


def test_claude_is_shown_the_units_of_the_file_it_is_about_to_touch(hook, repo, tmp_path):
    told = note(hook, tmp_path, repo / "src" / "login.py")
    assert told is not None
    assert "the code in src/login.py carries out" in told
    assert told.splitlines()[1:] == f"- auth:D001 {UNIT['title']}. {UNIT['statement']}".splitlines()
    # In the repository of the file, which is not the session's folder.
    assert (tmp_path / "ran").read_text() == f"{repo.resolve()} links show src/login.py\n"


def test_claude_is_told_to_change_small_decisions_itself_and_ask_about_those_that_matter(hook, repo, tmp_path):
    told = note(hook, tmp_path, repo / "src" / "login.py") or ""
    small = "Change a small decision yourself, revise its unit in the same pull request and name it in your report."
    matters = "a constraint, a decision that other work builds on or that is costly to change back, or one whose reason"
    assert small in told
    assert (
        "Before you go against one that matters, ask the user, or as a subagent stop and report it: " + matters in told
    )


def test_a_unit_is_shown_once_in_a_session_whatever_file_brings_it(hook, repo, tmp_path):
    assert note(hook, tmp_path, repo / "src" / "login.py")
    assert note(hook, tmp_path, repo / "src" / "login.py") is None
    # Its name alone is kept, beside the file's.
    assert shown_files(tmp_path)[0].read_text() == f"{repo.resolve()}/src/login.py\nauth:D001\n"
    answer(tmp_path, [UNIT, UNIT | {"unit": "auth:D0011"}])
    told = note(hook, tmp_path, repo / "src" / "other.py")
    assert told is not None
    assert "auth:D0011 " in told
    assert "- auth:D001 " not in told


def test_a_file_whose_units_were_all_shown_brings_no_note(hook, repo, tmp_path):
    answer(tmp_path, [UNIT, UNIT | {"unit": "auth:D002"}])
    assert note(hook, tmp_path, repo / "src" / "login.py")
    assert note(hook, tmp_path, repo / "src" / "other.py") is None


def test_a_file_is_not_taken_for_one_whose_name_starts_with_its_own(hook, repo, tmp_path):
    links = repo / "blueprint" / "auth" / ".links" / "D002.links.json"
    links.write_text(json.dumps({"anchors": [{"file": "src/App.tsx"}]}, indent=2))
    assert note(hook, tmp_path, repo / "src" / "App.ts") is None
    assert not (tmp_path / "ran").exists()
    assert note(hook, tmp_path, repo / "src" / "App.tsx")
    links.write_text(json.dumps({"anchors": [{"file": "src/App.ts"}]}, indent=2))
    answer(tmp_path, [UNIT | {"unit": "auth:D002"}])
    assert note(hook, tmp_path, repo / "src" / "App.ts")


def test_another_session_and_each_subagent_are_shown_it_again(hook, repo, tmp_path):
    file = repo / "src" / "login.py"
    assert note(hook, tmp_path, file)
    assert note(hook, tmp_path, file, agent_id="a1")
    assert note(hook, tmp_path, file, agent_id="a1") is None
    assert note(hook, tmp_path, file, agent_id="a2")
    assert note(hook, tmp_path, file, session_id="s-2")


def test_after_a_compaction_the_session_is_shown_it_again_and_its_subagents_are_not(hook, repo, tmp_path):
    file = repo / "src" / "login.py"
    note(hook, tmp_path, file)
    note(hook, tmp_path, file, agent_id="a1")
    note(hook, tmp_path, file, session_id="s-2")
    assert not run(hook, tmp_path, "SessionStart", source="compact")
    assert note(hook, tmp_path, file)
    assert note(hook, tmp_path, file, agent_id="a1") is None
    assert note(hook, tmp_path, file, session_id="s-2") is None


def test_a_session_start_drops_what_sessions_of_over_a_week_ago_were_shown(hook, repo, tmp_path):
    for session in ("new", "old", "older"):
        note(hook, tmp_path, repo / "src" / "login.py", session_id=session)
    [new, old, older] = shown_files(tmp_path)
    for file, days in ((new, 6), (old, 8), (older, 30)):
        past = time.time() - days * 24 * 3600 - 60
        os.utime(file, (past, past))
    run(hook, tmp_path, "SessionStart", source="startup")
    assert shown_files(tmp_path) == [new]


def test_a_file_no_links_file_names_does_not_run_the_command(hook, repo, tmp_path):
    (repo / "src" / "login.pyi").write_text("")
    # The root's login.py is not src/login.py, which a links file names.
    for file in (repo / "src" / "login.pyi", repo / "login.py", repo / "gone" / "x.py", tmp_path / "outside.py"):
        assert note(hook, tmp_path, file) is None
    assert not (tmp_path / "ran").exists()


def test_a_file_elsewhere_never_gets_the_units_of_the_sessions_repository(hook, repo, tmp_path):
    (tmp_path / "plain").mkdir()
    for file in (tmp_path / "plain" / "login.py", tmp_path / "gone" / "login.py"):
        # The hook's folder is the session's, and holds a linked file of the same name.
        assert note(hook, repo / "src", file) is None
    assert not (tmp_path / "ran").exists()


def test_a_file_reached_through_a_symlinked_folder_is_found_in_its_repository(hook, repo, tmp_path):
    (tmp_path / "short").symlink_to(repo / "src", target_is_directory=True)
    assert note(hook, tmp_path, tmp_path / "short" / "login.py")
    assert (tmp_path / "ran").read_text() == f"{repo.resolve()} links show src/login.py\n"


def test_a_file_linked_in_a_record_beneath_another_is_found(hook, repo, tmp_path):
    (repo / "blueprint" / "top").mkdir()
    (repo / "blueprint" / "auth").rename(repo / "blueprint" / "top" / "auth")
    assert note(hook, tmp_path, repo / "src" / "login.py")


def test_a_folder_above_the_repository_that_is_not_ascii_does_not_run_the_command(hook, repo, tmp_path):
    (tmp_path / "é").mkdir()
    moved = repo.rename(tmp_path / "é" / "repo")
    assert note(hook, tmp_path, moved / "src" / "not linked.py") is None
    assert not (tmp_path / "ran").exists()
    assert note(hook, tmp_path, moved / "src" / "login.py")


@pytest.mark.parametrize("name", ["[id].tsx", 'a "b".py'])
def test_a_linked_file_with_special_characters_in_its_name_is_found(hook, repo, tmp_path, name):
    links = repo / "blueprint" / "auth" / ".links" / "D002.links.json"
    links.write_text(json.dumps({"anchors": [{"file": f"src/{name}"}]}, indent=2))
    assert note(hook, tmp_path, repo / "src" / name)
    # Nor is it asked about again.
    assert note(hook, tmp_path, repo / "src" / name) is None
    assert len((tmp_path / "ran").read_text().splitlines()) == 1


@pytest.mark.parametrize("reply", ["", '{"status": "failed", "error": "unknown_command"}', '{"units": []}'])
def test_without_units_in_the_answer_it_says_nothing(hook, repo, tmp_path, reply):
    (tmp_path / "reply.json").write_text(reply)
    assert note(hook, tmp_path, repo / "src" / "login.py") is None


def test_a_file_the_command_answered_for_is_not_asked_about_again_and_one_it_did_not_is(hook, repo, tmp_path):
    file = repo / "src" / "login.py"
    (tmp_path / "reply.json").write_text('{"status": "failed"}')
    assert note(hook, tmp_path, file) is None
    answer(tmp_path, [])
    assert note(hook, tmp_path, file) is None
    answer(tmp_path, [UNIT])
    assert note(hook, tmp_path, file) is None
    assert len((tmp_path / "ran").read_text().splitlines()) == 2


def test_a_file_whose_name_is_not_ascii_is_asked_about(hook, repo, tmp_path):
    assert note(hook, tmp_path, repo / "src" / "é.py")


@pytest.mark.parametrize("fields", [{"session_id": "../../x"}, {"session_id": ""}, {"agent_id": "a/b"}])
def test_an_id_that_could_name_another_file_is_not_used(hook, repo, tmp_path, fields):
    assert note(hook, tmp_path, repo / "src" / "login.py", **fields) is None


def test_a_tool_call_that_names_no_file_is_let_through(hook, repo, tmp_path):
    assert not run(hook, tmp_path, "PreToolUse", tool_input={})


def test_many_units_stay_within_what_claude_code_passes_on_and_keep_their_titles(hook, repo, tmp_path):
    many = [{"unit": f"auth:D{n:03}", "title": f"Title {n}", "statement": "x" * 300} for n in range(1, 41)]
    answer(tmp_path, many)
    told = note(hook, tmp_path, repo / "src" / "login.py")
    assert told is not None
    assert len(told) < 10_000
    assert all(f"- {unit['unit']} {unit['title']}." in told for unit in many)
    assert told.count("x" * 300) > 20


def test_it_reads_the_reply_of_the_real_command(tmp_path):
    repo = tmp_path / "real"
    (repo / "src").mkdir(parents=True)
    launcher = str(HOOK.parents[1] / "bin" / "blueprint")

    def command(*args: str, stdin: object = None) -> None:
        subprocess.run(args, cwd=repo, input=json.dumps(stdin), check=True, capture_output=True, text=True)

    command("git", "init", "-q")
    command(launcher, "tree", "init", stdin={"name": "Sign-in", "short_name": "auth", "types": ["code"]})
    unit = {"title": "Users sign in", "statement": 'A "user" signs in.', "why": "To know them.", "topic": "purpose"}
    command(launcher, "unit", "create", "auth", "--kind", "D", stdin=unit)
    (repo / "src" / "login.py").write_text("def login():\n    return True\n")
    command("git", "add", "-A")
    link = {"anchors": [{"file": "src/login.py", "start": 1, "end": 2}]}
    command(launcher, "unit", "link", "auth", "--unit", "D001", stdin=link)
    event = {"session_id": "s", "tool_input": {"file_path": str(repo / "src" / "login.py")}}
    # A cache of its own for what was shown; uv keeps the user's, so nothing is fetched.
    uv_cache = subprocess.run(["uv", "cache", "dir"], check=True, capture_output=True, text=True).stdout.strip()
    env = os.environ | {"XDG_CACHE_HOME": str(tmp_path / "cache"), "UV_CACHE_DIR": uv_cache}
    printed = subprocess.run(
        [HOOK, "PreToolUse"], input=json.dumps(event), env=env, check=True, capture_output=True, text=True
    )
    told = json.loads(printed.stdout)["hookSpecificOutput"]["additionalContext"]
    assert told.endswith('\n- auth:D001 Users sign in. A "user" signs in.')
