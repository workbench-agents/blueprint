import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from blueprint.verify import scratch, trial
from tests.plugin.cli.blueprint.support import CLI, commit_all

LOCK = {
    "name": "no-lock",
    "edits": [{"file": "code.sh", "old": "locked=yes", "new": "locked=no"}],
    "tests": ["lock.sh"],
}
TESTS = {
    "lock.sh": '. ./code.sh\necho "locked is $locked" >&2\n[ "$locked" = yes ]\n',
    "name.sh": '. ./code.sh\n[ "$name" = login ]\n',
}


def settings(repo: Path, **table: str) -> None:
    lines = "".join(f"{key} = {json.dumps(value)}\n" for key, value in table.items())
    (repo / ".workbench.toml").write_text(f'[blueprint]\nversion = "0.1.0"\n\n[blueprint.verify]\n{lines}')


@pytest.fixture
def tested(repo, tmp_path_factory, monkeypatch) -> Path:
    # A repository whose tests are shell scripts that read code.sh, all committed.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    (repo / "code.sh").write_text("locked=yes\nname=login\n")
    for name, text in TESTS.items():
        (repo / name).write_text(text)
    settings(repo, test='run() { for t in "$@"; do sh "./$t" || return 1; done; }; run')
    commit_all(repo)
    return repo


def no_copy_left() -> bool:
    return not list(Path(tempfile.gettempdir()).iterdir())


def tried(cli, *breaks: dict) -> list[dict]:
    code, reply = cli("verify", "try", stdin={"breaks": list(breaks)})
    assert code == 0, reply
    assert no_copy_left()
    return reply["breaks"]


def refused(cli, *breaks: dict) -> dict:
    code, reply = cli("verify", "try", stdin={"breaks": list(breaks)})
    assert code == 1, reply
    assert no_copy_left()
    return reply


def of(new: str, old: str = "locked=yes", name: str = "one", tests: tuple[str, ...] = ("lock.sh",)) -> dict:
    return {"name": name, "edits": [{"file": "code.sh", "old": old, "new": new}], "tests": list(tests)}


def files(repo: Path) -> dict[str, bytes]:
    # A commit leaves git's own upkeep running for a moment, which holds this lock.
    held = repo / ".git" / "objects" / "maintenance.lock"
    return {str(path): path.read_bytes() for path in repo.rglob("*") if path != held and path.is_file()}


def test_a_break_is_caught_by_a_test_that_fails_with_it_and_missed_by_one_that_passes(cli, tested):
    before = signal.getsignal(signal.SIGTERM)
    [caught, missed] = tried(cli, LOCK, LOCK | {"name": "elsewhere", "tests": ["name.sh"]})
    assert caught == {"name": "no-lock", "result": "caught", "output": "locked is no"}
    assert missed == {"name": "elsewhere", "result": "missed", "output": ""}
    assert signal.getsignal(signal.SIGTERM) is before


def test_all_tests_named_run_and_each_break_starts_from_the_code_as_it_is(cli, tested):
    both = ("name.sh", "lock.sh")
    results = tried(
        cli,
        of("locked=no", name="a", tests=both),
        of("name=x", "name=login", name="b", tests=both),
        of("locked=yes # same", name="c", tests=both),
        of("locked=no", name="d", tests=both),
    )
    assert [one["result"] for one in results] == ["caught", "caught", "missed", "caught"]


def test_the_edits_of_a_break_are_made_as_one_also_in_one_file(cli, tested):
    edits = [
        {"file": "code.sh", "old": "locked=yes\nname=login\n", "new": ""},
    ]
    more = [
        {"file": "code.sh", "old": "locked=yes", "new": "a=1"},
        {"file": "code.sh", "old": "a=1", "new": "locked=no"},
    ]
    two = [{"file": "code.sh", "old": "yes", "new": "no"}, {"file": "lock.sh", "old": "= yes", "new": "= no"}]
    results = tried(
        cli,
        {"name": "emptied", "edits": edits, "tests": ["lock.sh"]},
        {"name": "one after the other", "edits": more, "tests": ["lock.sh"]},
        {"name": "two files", "edits": two, "tests": ["lock.sh"]},
    )
    assert [one["result"] for one in results] == ["caught", "caught", "missed"]


def test_a_test_that_fails_without_the_break_too_tells_nothing(cli, tested):
    [one] = tried(cli, of("locked=no", tests=("lock.sh", "gone.sh")))
    assert one["result"] == "fails_anyway"
    assert "locked is no" in one["output"]
    assert "locked is yes" in one["output_without"]


def test_a_break_that_hangs_a_test_is_caught(cli, tested, monkeypatch):
    monkeypatch.setattr(trial, "TEST_SECONDS", 1)
    [one] = tried(cli, of("sleep 60"))
    assert (one["result"], "Stopped after 1 seconds." in one["output"]) == ("caught", True)


def test_what_the_tests_leave_running_is_stopped_and_holds_nothing_up(cli, tested, tmp_path_factory):
    mark = tmp_path_factory.mktemp("out") / "pid"
    start = time.monotonic()
    [one] = tried(cli, of(f"sleep 60 & echo $! > {mark}; locked=no"))
    assert one["result"] == "caught"
    assert time.monotonic() - start < 30
    with pytest.raises(ProcessLookupError):
        for _ in range(50):  # until init has taken its exit status
            os.kill(int(mark.read_text()), 0)
            time.sleep(0.1)


def test_the_repository_is_not_changed_and_the_copy_has_what_is_not_committed(cli, tested):
    (tested / "code.sh").write_text("locked=maybe\nname=login\n")
    (tested / "new.sh").write_text('. ./code.sh\n[ "$locked" = maybe ] && [ ! -e name.sh ] && [ ! -e skipped ]\n')
    (tested / "name.sh").unlink()
    (tested / "skipped").write_text("")
    (tested / ".gitignore").write_text("skipped\n")
    before = files(tested)
    [one, other] = tried(
        cli,
        of("locked=no; echo x > made; rm new.sh", "locked=maybe", tests=("new.sh",)),
        of("name=x", "name=login", name="other", tests=("new.sh",)),
    )
    assert (one["result"], other["result"]) == ("caught", "missed")
    assert files(tested) == before


def test_the_tests_get_an_empty_home_and_none_of_the_users_environment(cli, tested, monkeypatch, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    (home / "precious").write_text("")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("SECRET_TOKEN", "hush")
    kept = {"HTTPS_PROXY": "http://proxy.test", "LANG": "C", "LC_ALL": "C", "TZ": "UTC", "SSL_CERT_FILE": "/ca"}
    for name, value in kept.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tested / "bin"), os.environ["PATH"]]))
    lines = [
        ". ./code.sh",
        'rm -rf ~/* "${XDG_CONFIG_HOME:-$HOME}"',
        'env | grep -E "^(HOME|TMPDIR|HTTPS_|SECRET_|XDG_|PATH|LANG|LC_ALL|TZ|SSL_)"',
        'echo "remote:$(git remote)"',
    ]
    (tested / "env.sh").write_text("\n".join(lines))
    [one] = tried(cli, of("locked=no", tests=("env.sh",)))
    assert one["result"] == "missed"
    seen = dict(line.split("=", 1) for line in one["output"].splitlines() if "=" in line)
    assert (home / "precious").exists()
    assert {str(Path(seen[name]).parent.parent.parent) for name in ("HOME", "TMPDIR")} == {tempfile.gettempdir()}
    assert kept.items() <= seen.items()
    assert not {"SECRET_TOKEN", "XDG_CONFIG_HOME"} & seen.keys()
    assert str(tested) not in seen["PATH"]
    assert one["output"].endswith("remote:"), "nothing broken can push to the repository"


def test_the_setup_runs_once_in_the_copy_and_what_it_makes_stays(cli, tested, tmp_path_factory):
    log = tmp_path_factory.mktemp("out") / "log"
    settings(tested, test="[ -e installed ] && sh", setup=f"echo ran >> {log}; echo x > installed")
    results = tried(cli, LOCK, LOCK | {"name": "again"})
    assert [one["result"] for one in results] == ["caught", "caught"]
    assert log.read_text() == "ran\n"
    assert not (tested / "installed").exists()


def test_a_setup_that_fails_is_refused_with_what_it_said(cli, tested):
    settings(tested, test="sh", setup="echo no network; exit 3")
    reply = refused(cli, LOCK)
    assert reply["error"] == "environment"
    assert "no network" in reply["message"]


def test_a_changed_file_is_newer_than_what_the_setup_built_of_it(cli, tested):
    # A tool that compares only the seconds, as Python does, would else keep what it built.
    settings(tested, test="sh", setup="touch built")
    look = "import os; print(int(os.stat('code.sh').st_mtime) > os.stat('built').st_mtime)"
    (tested / "newer.sh").write_text(f'[ "$({sys.executable} -c "{look}")" = True ]\n')
    assert tried(cli, of("locked=no", tests=("newer.sh",)))[0]["result"] == "missed"


def test_past_the_time_of_a_call_a_break_is_not_tried(cli, tested, monkeypatch):
    monkeypatch.setattr(trial, "CALL_SECONDS", -1)
    assert tried(cli, LOCK) == [{"name": "no-lock", "result": "not_tried"}]


def test_with_no_time_left_for_the_run_without_the_break_it_is_not_tried(cli, tested, monkeypatch):
    monkeypatch.setattr(trial, "CALL_SECONDS", 2)
    assert tried(cli, of("sleep 3; locked=no")) == [{"name": "one", "result": "not_tried"}]


def test_nothing_a_run_leaves_or_deletes_reaches_the_next(cli, tested):
    (tested / ".gitignore").write_text("kept\n")
    (tested / "clean.sh").write_text(
        '. ./code.sh\n[ "$locked" = yes ] && [ -z "$(ls -A ~ "$TMPDIR" | grep -v :)" ] && [ ! -e kept ] && '
        '[ ! -e nested ] && [ -e name.sh ] && [ "$(git log -1 --format=%s)" = records ]\n'
    )
    leave = (
        "touch ~/left $TMPDIR/left kept; git init -q nested; rm name.sh; "
        "git -c user.name=T -c user.email=t@example.com commit -q --allow-empty -m left; "
    )
    results = tried(
        cli,
        of(f"{leave}locked=no", tests=("clean.sh",)),
        of("locked=yes # same", name="after", tests=("clean.sh",)),
        of("rm -rf .git; locked=no", name="no git", tests=("clean.sh",)),
        of("locked=yes # same", name="after that", tests=("clean.sh",)),
    )
    assert [one["result"] for one in results] == ["caught", "missed", "caught", "missed"]


def test_no_symlink_of_the_copy_leads_to_the_users_files(cli, tested, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "f").write_text("mine")
    (tested / "committed").symlink_to(outside)
    (tested / "became").symlink_to(outside)
    (tested / "inside").symlink_to("code.sh")
    commit_all(tested)
    (tested / "became").unlink()
    (tested / "became").mkdir()
    (tested / "became" / "f").write_text("new")
    (tested / "untracked").symlink_to(outside)
    (tested / "links.sh").write_text(
        "rm -rf committed/* untracked/*; . ./inside\n[ ! -e committed ] && [ ! -e untracked ] && "
        '[ "$(cat became/f)" = new ] && [ "$locked" = no ]\n'
    )
    [one] = tried(cli, of("locked=no", tests=("links.sh",)))
    assert one["result"] == "missed", one
    assert (outside / "f").read_text() == "mine"


def test_a_file_that_became_a_folder_and_the_reverse_are_copied_so(cli, tested):
    (tested / "folder").mkdir()
    (tested / "folder" / "a").write_text("")
    commit_all(tested)
    (tested / "folder" / "a").unlink()
    (tested / "folder").rmdir()
    (tested / "folder").write_text("")
    (tested / "name.sh").unlink()
    (tested / "name.sh").mkdir()
    (tested / "name.sh" / "deep").write_text("")
    (tested / "turned.sh").write_text("[ -f folder ] && [ -f name.sh/deep ]\n")
    assert tried(cli, of("locked=no", tests=("turned.sh",)))[0]["result"] == "missed"


def test_without_its_git_the_copy_is_no_part_of_a_repository_around_it(cli, tested, monkeypatch):
    # The temporary folder can be inside the user's repository.
    inside = tested / "tmp"
    inside.mkdir()
    (tested / ".gitignore").write_text("tmp\n")
    monkeypatch.setattr(tempfile, "tempdir", str(inside))
    (tested / "code.sh").write_text("locked=yes\nname=login\nmine=1\n")
    tried(cli, of("rm -rf .git; git reset -q --hard; locked=no"))
    assert (tested / "code.sh").read_text().endswith("mine=1\n")


def test_no_hook_of_the_users_runs_and_a_remote_of_another_name_is_gone_too(cli, tested, monkeypatch, tmp_path_factory):
    folder = tmp_path_factory.mktemp("hooks")
    hook = folder / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {folder}/ran\n")
    hook.chmod(0o755)
    config = folder / "config"
    config.write_text(
        f"[core]\n\thooksPath = {folder}\n[clone]\n\tdefaultRemoteName = up\n[init]\n\ttemplateDir = {folder}\n"
    )
    (folder / "config.d").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    (tested / "remote.sh").write_text('[ -z "$(git remote)" ] && [ ! -e .git/config.d ]\n')
    assert tried(cli, of("locked=no", tests=("remote.sh",)))[0]["result"] == "missed"
    assert not (folder / "ran").exists()


def test_a_program_of_another_working_tree_is_not_on_the_path(cli, tested, monkeypatch, tmp_path_factory):
    tree = tmp_path_factory.mktemp("trees") / "one"
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(tree)], cwd=tested, check=True)
    monkeypatch.chdir(tree)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tested / "bin"), os.environ["PATH"]]))
    (tree / "path.sh").write_text("echo $PATH\n")
    [one] = tried(cli, of("locked=no", tests=("path.sh",)))
    assert one["result"] == "missed"
    assert str(tested) not in one["output"]


def test_the_variables_of_a_git_hook_do_not_send_git_to_the_repository(cli, tested, monkeypatch):
    subprocess.run(["git", "remote", "add", "origin", "https://example.com/r"], cwd=tested, check=True)
    before = files(tested)
    monkeypatch.setenv("GIT_DIR", str(tested / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tested))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tested / ".git" / "index"))
    assert tried(cli, LOCK)[0]["result"] == "caught"
    assert files(tested) == before


def test_a_folder_that_became_a_symlink_and_one_to_itself_stop_nothing(cli, tested):
    (tested / "early").mkdir()
    (tested / "early" / "f").write_text("")
    (tested / "self").symlink_to("self")
    commit_all(tested)
    (tested / "early").rename(tested / "now")
    (tested / "early").symlink_to("now")
    (tested / "turned.sh").write_text("[ -L early ] && [ -f early/f ] && [ ! -L self ]\n")
    assert tried(cli, of("locked=no", tests=("turned.sh",)))[0]["result"] == "missed"


def test_a_pipe_the_setup_leaves_stops_nothing(cli, tested):
    settings(tested, test="sh", setup="mkfifo ~/pipe")
    assert tried(cli, LOCK)[0]["result"] == "caught"


def test_the_run_without_a_break_is_made_once_for_the_same_tests(cli, tested, tmp_path_factory):
    log = tmp_path_factory.mktemp("out") / "log"
    settings(tested, test=f"echo ran >> {log}; sh")
    tried(cli, LOCK, LOCK | {"name": "again"})
    assert log.read_text() == "ran\n" * 3


def test_a_call_ends_within_the_ten_minutes_of_a_command_and_a_slow_setup_leaves_room_for_a_break(cli):
    assert trial.CALL_SECONDS + trial.TEST_SECONDS < 600
    assert trial.SETUP_SECONDS + trial.TEST_SECONDS < trial.CALL_SECONDS


def test_two_spellings_of_a_file_are_one_file(cli, tested):
    edits = [{"file": "code.sh", "old": "yes", "new": "no"}, {"file": "./code.sh", "old": "login", "new": "x"}]
    assert tried(cli, {"name": "a", "edits": edits, "tests": ["lock.sh"]})[0]["result"] == "caught"


def test_a_test_that_prints_without_end_is_stopped(cli, tested, monkeypatch):
    monkeypatch.setattr(scratch, "LOG_LIMIT", 1000)
    [one] = tried(cli, of("yes"))
    assert one["result"] == "caught"
    assert one["output"].endswith("printed without end.")
    assert len(one["output"]) < 1600


def test_a_folder_no_one_may_write_to_or_read_is_deleted_too(cli, tested):
    [one] = tried(cli, of("mkdir -p ~/a/b ~/c; chmod 500 ~/a; chmod 0 ~/c; locked=no"))
    assert one["result"] == "caught"


def test_a_break_that_writes_over_gits_objects_leaves_the_repositorys_own_whole(cli, tested):
    tried(cli, of("chmod -R u+w .git; for f in .git/objects/??/*; do echo x > $f; done; locked=yes"))
    subprocess.run(["git", "fsck", "--strict"], cwd=tested, check=True, capture_output=True)


def test_a_long_output_is_cut_to_its_end(cli, tested, monkeypatch):
    monkeypatch.setattr(scratch, "OUTPUT_LIMIT", 6)
    [one] = tried(cli, LOCK)
    assert one["output"] == "[...] is no"


def test_every_edit_that_does_not_fit_is_named_before_anything_runs(cli, tested, tmp_path_factory):
    log = tmp_path_factory.mktemp("out") / "log"
    settings(tested, test="sh", setup=f"touch {log}")
    (tested / "bytes").write_bytes(b"\xff")
    (tested / "link").symlink_to(log.parent)
    edits = {
        "gone": {"file": "gone.sh", "old": "a", "new": "b"},
        "outside": {"file": "../home", "old": "a", "new": "b"},
        "full": {"file": str(tested / "code.sh"), "old": "yes", "new": "no"},
        "link": {"file": "link/log2", "old": "a", "new": "b"},
        "bytes": {"file": "bytes", "old": "a", "new": "b"},
        "twice": {"file": "code.sh", "old": "e", "new": "b"},
        "never": {"file": "code.sh", "old": "nowhere", "new": "b"},
    }
    (log.parent / "log2").write_text("a")
    reply = refused(cli, *({"name": name, "edits": [edit], "tests": ["lock.sh"]} for name, edit in edits.items()))
    assert reply["error"] == "invalid_input"
    assert [name for name in edits if f"{name}: " not in reply["message"]] == []
    assert "old stands 3 times" in reply["message"]
    assert not log.exists()


@pytest.mark.parametrize(
    ("sent", "said"),
    [
        ([], "breaks"),
        ([LOCK, LOCK], "two breaks have the name no-lock"),
        ([LOCK | {"tests": []}], "tests"),
        ([LOCK | {"tests": ["a\0b"]}], "tests"),
        ([LOCK | {"edits": []}], "edits"),
        ([of("locked=yes")], "old and new are the same"),
        ([LOCK | {"name": str(number)} for number in range(51)], "at most 50"),
    ],
)
def test_a_form_that_does_not_fit_is_refused(cli, tested, sent, said):
    reply = refused(cli, *sent)
    assert (reply["error"], said in reply["message"]) == ("invalid_input", True), reply


def test_a_repository_that_does_not_say_how_its_tests_run_is_refused(cli, tested):
    (tested / ".workbench.toml").write_text('[blueprint]\nversion = "0.1.0"\n')
    reply = refused(cli, LOCK)
    assert reply["error"] == "not_allowed_now"
    assert "[blueprint.verify]" in reply["hint"]


@pytest.mark.parametrize("table", [{"setup": "true"}, {"test": ""}, {"test": "sh", "more": "x"}])
def test_a_table_that_cannot_be_used_is_refused(cli, tested, table):
    settings(tested, **table)
    assert refused(cli, LOCK)["error"] == "environment"


def test_an_extra_argument_is_refused(cli, tested):
    code, reply = cli("verify", "try", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")


def test_the_schema_of_the_form_and_the_results_is_that_of_verify_schema(cli):
    _, reply = cli("verify", "schema")
    assert "breaks" in reply["try"]["schema"]["properties"]
    assert list(reply["try"]["results"]) == ["caught", "missed", "fails_anyway", "not_tried"]


@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGHUP])
def test_a_call_that_is_stopped_deletes_the_copy(tested, tmp_path_factory, stop):
    copies = tmp_path_factory.mktemp("stopped")
    sent = copies.parent / "breaks.json"
    sent.write_text(json.dumps({"breaks": [of("sleep 60")]}))
    program = f"import sys; sys.path.insert(0, {str(CLI)!r}); from blueprint.cli.main import main; main(sys.argv[1:])"
    call = subprocess.Popen(
        [sys.executable, "-c", program, "verify", "try", "--from", str(sent)],
        cwd=tested,
        env=os.environ | {"TMPDIR": str(copies)},
        stdout=subprocess.PIPE,
    )
    for _ in range(300):
        if list(copies.glob("*/output")):
            break
        time.sleep(0.1)
    call.send_signal(stop)
    call.communicate(timeout=30)
    assert list(copies.iterdir()) == []
