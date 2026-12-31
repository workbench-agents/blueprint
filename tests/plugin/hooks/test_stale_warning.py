import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[3] / "plugin" / "hooks" / "stale-warning.sh"
SYSTEM_PATH = "/usr/bin:/bin"
STALE = {
    "unit": "auth:D001",
    "state": "implemented",
    "cited": [{"unit": "auth:D009", "kept": "D009", "now": "D009"}],
    "reasons": ["cited_unit_revised"],
}


@pytest.fixture
def hook(tmp_path: Path) -> Path:
    # The hook in a plugin of its own, whose blueprint command answers with the file reply.json and notes where it ran.
    plugin = tmp_path / "a plugin"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "bin").mkdir()
    shutil.copy(HOOK, plugin / "hooks")
    shutil.copytree(HOOK.parents[1] / "lib", plugin / "lib")
    launcher = plugin / "bin" / "blueprint"
    launcher.write_text(f'#!/bin/sh\npwd -P >>"{tmp_path}/ran"\ncat "{tmp_path}/reply.json"\necho noise >&2\n')
    launcher.chmod(0o755)
    answer(tmp_path, [STALE])
    return plugin / "hooks" / HOOK.name


def answer(tmp_path: Path, stale: list[dict]) -> None:
    (tmp_path / "reply.json").write_text(json.dumps({"status": "ok", "stale": stale, "planned": ["auth:D002"]}))


def repository(folder: Path) -> Path:
    (folder / "blueprint" / "top").mkdir(parents=True)
    (folder / "blueprint" / "top" / "record.json").write_text("{}", encoding="utf-8")
    (folder / ".git").mkdir()
    return folder


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return repository(tmp_path / "a repo")


def note(hook: Path, cwd: Path, command: str, env: dict[str, str] | None = None) -> str | None:
    # Claude Code writes its event with no space after a colon.
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": {"command": "ls"}}
    result = subprocess.run(
        [hook], check=False, cwd=cwd, env=env or {"PATH": SYSTEM_PATH, "HOME": str(cwd.parent)},
        input=json.dumps(event, separators=(",", ":")), capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    assert (result.returncode, result.stderr) == (0, "")
    if not result.stdout:
        return None
    output = json.loads(result.stdout)
    # Only a note: no decision, so nothing is blocked.
    assert set(output) == {"hookSpecificOutput"}
    assert set(output["hookSpecificOutput"]) == {"hookEventName", "additionalContext"}
    assert output["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    return output["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'a \"quoted\" message'",
        "git push",
        "git add -A && git commit -m x",
        "git add -A\ngit push -u origin x",
        "git -c user.name=x commit",
        "git -c user.name=\"A B\" -c 'user.email=a b' commit -m x",
        "git --git-dir=.git commit",
        "GIT_TRACE=1 git push",
        "git --no-pager commit -m x",
        "git\tcommit -m x",
        "/usr/bin/git push",
    ],
)
def test_after_a_commit_or_a_push_claude_is_told_the_stale_units(hook, repo, command):
    told = note(hook, repo, command)
    assert told is not None
    assert f"stale units in {repo}: auth:D001. " in told
    assert "auth:D009" not in told
    # Sync judges them; linking them by hand would pass the merge gate without a judgement.
    assert "run the skill blueprint:sync" in told
    assert "Do not link them again by hand" in told


@pytest.mark.parametrize("command", ["git status", "git log --grep=push", "git commit-tree x", "ls", "digit push"])
def test_after_any_other_command_nothing_is_checked(hook, repo, tmp_path, command):
    assert note(hook, repo, command) is None
    assert not (tmp_path / "ran").exists()


def test_with_no_stale_unit_it_says_nothing(hook, repo, tmp_path):
    answer(tmp_path, [])
    assert note(hook, repo, "git push") is None
    assert (tmp_path / "ran").exists()


@pytest.mark.parametrize("reply", ["", '{"status": "failed", "error": "unknown_command"}'])
def test_without_an_answer_from_the_check_it_says_nothing(hook, repo, tmp_path, reply):
    (tmp_path / "reply.json").write_text(reply)
    assert note(hook, repo, "git push") is None


def test_a_repository_without_records_is_not_checked(hook, tmp_path):
    (tmp_path / "plain" / ".git").mkdir(parents=True)
    assert note(hook, tmp_path / "plain", "git push") is None
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize(
    "command",
    [
        "cd '{other}' && git commit -m x",
        'cd "{other}/blueprint"; git push',
        "cd ../other\ngit push",
        "cd ~/other && git push",
        "git -C '{other}' push",
        "git -C ../other commit -m x",
        "git -C ../other -c user.name=x commit",
        "git -c user.name=x -C ../other --no-pager commit",
        "git -C ../other commit -m 'git -C /elsewhere push'",
    ],
)
def test_the_repository_the_command_worked_in_is_the_one_checked(hook, repo, tmp_path, command):
    other = repository(tmp_path / "other")
    told = note(hook, repo, command.format(other=other))
    assert told is not None
    assert f"stale units in {other}: " in told
    assert (tmp_path / "ran").read_text().splitlines() == [str(other.resolve())]


@pytest.mark.parametrize(
    "command",
    ['cd "$THERE" && git push', "cd gone && git push", "git -C $THERE push", 'cd "$THERE" && git -C ../other push'],
)
def test_a_folder_it_cannot_enter_is_not_guessed_at(hook, repo, tmp_path, command):
    repository(tmp_path / "other")
    assert note(hook, repo, command) is None
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize(
    "command",
    [
        "cd ../other && git -C . push",
        "git -C ../other -C blueprint push",
        "cd ../other || exit 1; git push",
        "cd ../other 2>/dev/null && git push",
        'cd "$THERE" && git -C {other} push',
    ],
)
def test_the_leading_cd_and_each_git_c_are_followed_in_turn(hook, repo, tmp_path, command):
    other = repository(tmp_path / "other")
    assert f"stale units in {other}: " in (note(hook, repo, command.format(other=other)) or "")


def test_a_second_git_c_is_followed_from_the_first(hook, repo, tmp_path):
    other = repository(tmp_path / "other")
    assert f"stale units in {other}: " in (note(hook, repo, "git -C .. -C other push") or "")


def test_a_cd_that_does_not_lead_the_command_is_not_followed(hook, repo, tmp_path):
    repository(tmp_path / "other")
    assert f"stale units in {repo}: " in (note(hook, repo, "git add -A && cd ../other && git push") or "")


def test_after_a_failed_command_the_note_answers_that_event(hook, repo):
    event = {"tool_name": "Bash", "tool_input": {"command": "git commit -m x && false"}}
    result = subprocess.run(
        [hook, "PostToolUseFailure"], check=True, cwd=repo, env={"PATH": SYSTEM_PATH}, input=json.dumps(event),
        capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PostToolUseFailure"
    assert "auth:D001. " in output["additionalContext"]


def test_a_cd_claude_code_has_already_followed_is_not_followed_again(hook, repo):
    told = note(hook, repo / "blueprint", "cd blueprint && git push")
    assert told is not None
    assert f"stale units in {repo}: " in told


def test_a_followed_cd_is_known_by_its_name_with_a_slash_at_the_end_too(hook, repo):
    assert f"stale units in {repo}: " in (note(hook, repo / "blueprint", "cd blueprint/ && git push") or "")


@pytest.mark.parametrize("command", ["git -C 'a repo' push", "cd 'a repo' && git -C 'a repo' push"])
def test_a_git_c_with_the_name_of_the_folder_it_is_in_is_not_taken_as_followed(hook, repo, tmp_path, command):
    assert note(hook, repo, command) is None
    assert not (tmp_path / "ran").exists()


def test_cdpath_puts_nothing_before_the_note(hook, repo):
    env = {"PATH": SYSTEM_PATH, "CDPATH": str(repo)}
    told = note(hook, repo, "cd blueprint && git push", env)
    assert told is not None
    assert f"stale units in {repo}: " in told


def test_a_path_with_quotes_backslashes_and_tabs_is_named_as_it_is(hook, tmp_path):
    odd = repository(tmp_path / 'an "odd"\\path\there')
    told = note(hook, odd, "git push")
    assert told is not None
    assert f"stale units in {odd}: " in told


def test_without_iconv_the_folder_and_the_units_are_told_all_the_same(hook, repo, tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("sh", "dirname", "grep", "sed", "head", "find", "cut", "wc", "tr", "awk", "cat"):
        (tools / tool).symlink_to(shutil.which(tool, path=SYSTEM_PATH))
    told = note(hook, repo, "git push", {"PATH": str(tools)})
    assert told is not None
    assert f"stale units in {repo}: auth:D001. " in told


def test_each_of_several_stale_units_is_named(hook, repo, tmp_path):
    answer(tmp_path, [STALE | {"unit": f"auth:D00{number}"} for number in (1, 2, 3)])
    assert f"stale units in {repo}: auth:D001, auth:D002, auth:D003. " in (note(hook, repo, "git push") or "")


def test_many_stale_units_are_named_up_to_twenty(hook, repo, tmp_path):
    answer(tmp_path, [STALE | {"unit": f"auth:D{number:03}"} for number in range(1, 24)])
    told = note(hook, repo, "git push")
    assert told is not None
    assert "auth:D020 and 3 more." in told


def test_it_reads_the_reply_of_the_real_command(tmp_path):
    repo = tmp_path / "real"
    repo.mkdir()

    def run(*args: str, stdin: object = None) -> None:
        subprocess.run(args, cwd=repo, input=json.dumps(stdin), check=True, capture_output=True, text=True)

    launcher = str(HOOK.parents[1] / "bin" / "blueprint")
    run("git", "init", "-q")
    run(launcher, "tree", "init", stdin={"name": "Sign-in", "short_name": "auth", "types": ["code"]})
    unit = {"title": "Users sign in", "statement": "A user signs in.", "why": "To know them.", "topic": "purpose"}
    run(launcher, "unit", "create", "auth", "--kind", "D", stdin=unit)
    (repo / "login.py").write_text("def login():\n    return True\n")
    run("git", "add", "-A")
    run(
        launcher,
        "unit",
        "link",
        "auth",
        "--unit",
        "D001",
        stdin={"anchors": [{"file": "login.py", "start": 1, "end": 2}]},
    )
    env = dict(os.environ)
    assert note(HOOK, repo, "git commit -m x", env) is None
    (repo / "login.py").write_text("def login():\n    return False\n")
    told = note(HOOK, repo, "git commit -m x", env)
    assert told is not None
    assert ": auth:D001. " in told
