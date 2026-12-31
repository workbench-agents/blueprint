import json
import subprocess
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import links_file, refused_as_damaged, write_links

PIN = '[blueprint]\nversion = "0.1.0"\n\n'
FOLDERS = 'code = ["src"]\ntests = ["tests"]\n'


def name(repo: Path, table: str) -> None:
    (repo / ".workbench.toml").write_text(f"{PIN}[blueprint.coverage]\n{table}")


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth:D001 is linked to 2 of the 5 lines of src/login.py that are not blank, and to its whole test.
    linked_repo(repo, cli)
    name(repo, FOLDERS)
    return repo


def add(repo: Path, file: str, content: str | bytes) -> None:
    path = repo / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    git(repo, "add", file)


def link(cli, **places: list[tuple[str, int, int]]) -> None:
    # A second unit, auth:D002, linked to the lines given.
    sent = {kind: [dict(zip(("file", "start", "end"), place)) for place in of] for kind, of in places.items()}
    code, reply = cli("unit", "link", "auth", "--unit", "D002", stdin=sent)
    assert code == 0, reply


def show(cli) -> dict:
    code, reply = cli("coverage", "show")
    assert code == 0, reply
    return reply


def files(part: dict) -> dict[str, tuple[int, int]]:
    return {row["file"]: (row["covered"], row["lines"]) for row in part["files"]}


def refused(cli, error: str) -> dict:
    code, reply = cli("coverage", "show")
    assert (code, reply["error"]) == (1, error), reply
    return reply


def test_code_is_covered_by_anchors_and_tests_by_proofs_in_all_and_by_file(linked, cli):
    reply = show(cli)
    assert {field: value for field, value in reply.items() if field not in {"status", "next"}} == {
        "code": {
            "share": 40,
            "covered": 2,
            "lines": 5,
            "files": [{"file": "src/login.py", "share": 40, "covered": 2, "lines": 5}],
        },
        "tests": {
            "share": 100,
            "covered": 2,
            "lines": 2,
            "files": [{"file": "tests/test_login.py", "share": 100, "covered": 2, "lines": 2}],
        },
        "outside": [],
    }


def test_a_proof_covers_no_code_and_an_anchor_no_test(linked, cli):
    add(linked, "src/selftest.py", "t = 1\n")
    add(linked, "tests/helper.py", "h = 1\n")
    link(cli, anchors=[("tests/helper.py", 1, 1)], proofs=[("src/selftest.py", 1, 1)])
    reply = show(cli)
    assert files(reply["code"])["src/selftest.py"] == (0, 1)
    assert files(reply["tests"])["tests/helper.py"] == (0, 1)


def test_a_file_no_unit_is_linked_to_counts_and_the_most_uncovered_come_first(linked, cli):
    add(linked, "src/none.py", "x = 1\n" * 10)
    add(linked, "src/most.py", "".join(f"x{number} = 1\n" for number in range(20)))
    add(linked, "src/small.py", "# a comment counts, a line of spaces does not\n \t\nx = 1\n")
    link(cli, anchors=[("src/most.py", 1, 19)])
    code = show(cli)["code"]
    assert list(files(code).items()) == [
        ("src/none.py", (0, 10)),
        ("src/login.py", (2, 5)),
        ("src/small.py", (0, 2)),
        ("src/most.py", (19, 20)),
    ]
    assert (code["covered"], code["lines"], code["share"]) == (21, 37, 56)  # 56.8, rounded down


def test_a_line_two_units_are_linked_to_counts_once(linked, cli):
    link(cli, anchors=[("src/login.py", 4, 8)])
    assert files(show(cli)["code"]) == {"src/login.py": (3, 5)}


def test_each_place_in_a_file_covers_its_lines(linked, cli):
    link(cli, anchors=[("src/login.py", 1, 1), ("src/login.py", 8, 9)])
    assert files(show(cli)["code"]) == {"src/login.py": (5, 5)}


def test_each_proof_of_a_unit_covers_its_lines_of_the_tests(linked, cli):
    add(linked, "tests/test_more.py", "a = 1\nb = 2\nc = 3\n")
    link(cli, anchors=[("src/login.py", 1, 1)], proofs=[("tests/test_more.py", 1, 1), ("tests/test_more.py", 3, 3)])
    assert files(show(cli)["tests"]) == {"tests/test_login.py": (2, 2), "tests/test_more.py": (2, 3)}


def test_only_text_that_git_holds_counts(linked, cli):
    add(linked, "src/icon.png", b"\x89PNG\n\0\0\nx\n")
    add(linked, "src/__init__.py", "")
    (linked / "src" / "link.py").symlink_to("login.py")
    git(linked, "add", "src/link.py")
    (linked / "src" / "untracked.py").write_text("x = 1\n")
    add(linked, "src/deleted.py", "x = 1\n")
    (linked / "src" / "deleted.py").unlink()
    assert files(show(cli)["code"]) == {"src/login.py": (2, 5)}


def test_the_files_of_every_entry_count(linked, cli):
    add(linked, "lib/salt.py", "s = 1\n")
    add(linked, "checks/salt.py", "c = 1\n")
    name(linked, 'code = ["src", "lib"]\ntests = ["tests", "checks"]\n')
    reply = show(cli)
    assert files(reply["code"]) == {"src/login.py": (2, 5), "lib/salt.py": (0, 1)}
    assert files(reply["tests"]) == {"tests/test_login.py": (2, 2), "checks/salt.py": (0, 1)}


def test_a_pattern_names_tests_beside_the_code_and_leave_out_takes_files_out(linked, cli):
    add(linked, "src/deep/login_test.go", "a\nb\n")
    add(linked, "src/uv.lock", "a\nb\n")
    add(linked, "src/made_test.go", "a\nb\n")
    name(linked, 'code = ["src"]\ntests = ["*_test.go"]\nleave_out = ["*.lock", "src/made_test.go"]\n')
    reply = show(cli)
    assert files(reply["code"]) == {"src/login.py": (2, 5)}
    assert files(reply["tests"]) == {"src/deep/login_test.go": (0, 2)}


def test_tests_that_are_all_left_out_still_have_their_share(linked, cli):
    name(linked, 'code = ["src"]\ntests = ["tests"]\nleave_out = ["tests"]\n')
    assert show(cli)["tests"] == {"share": 0, "covered": 0, "lines": 0, "files": []}


def test_a_linked_file_outside_what_is_named_is_told_and_one_left_out_is_not(linked, cli):
    add(linked, "tools/run.sh", "run\n")
    link(cli, anchors=[("tools/run.sh", 1, 1)])
    name(linked, 'code = ["src"]\n')
    reply = show(cli)
    assert reply["tests"] is None
    assert reply["outside"] == ["tests/test_login.py", "tools/run.sh"]
    name(linked, 'code = ["src"]\nleave_out = ["tests", "tools"]\n')
    assert show(cli)["outside"] == []


def test_lines_that_shifted_or_moved_are_covered_where_they_are_now(linked, cli):
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n\nx = 1\n")
    assert files(show(cli)["code"]) == {"src/login.py": (2, 7)}
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    assert files(show(cli)["code"]) == {"src/signin.py": (2, 7)}


def test_a_stale_unit_covers_nothing(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return user")
    reply = show(cli)
    assert (reply["code"]["covered"], reply["tests"]["covered"]) == (0, 0)


def test_a_file_only_a_stale_unit_is_linked_to_is_not_told(linked, cli):
    name(linked, 'code = ["src"]\n')
    assert show(cli)["outside"] == ["tests/test_login.py"]
    edit(linked, "src/login.py", "return check(user)", "return user")
    assert show(cli)["outside"] == []


@pytest.mark.parametrize("text", [None, "", PIN])
def test_a_repository_that_does_not_name_its_code_is_told_how(linked, cli, text):
    path = linked / ".workbench.toml"
    path.unlink()
    if text is not None:
        path.write_text(text)
    reply = refused(cli, "not_allowed_now")
    assert str(path) in reply["message"]
    assert "[blueprint.coverage]" in reply["hint"]
    assert reply["hint"].index("`blueprint repo setup` first") < reply["hint"].index("[blueprint.coverage]")
    assert 'code = ["src"]' in reply["hint"]


@pytest.mark.parametrize(
    ("table", "field"),
    [
        ("", "code"),
        ("code = []\n", "code"),
        ('code = "src"\n', "code"),
        ('code = [""]\n', "code.0"),
        ('code = ["src"]\nomit = ["x"]\n', "omit"),
    ],
)
def test_a_table_that_cannot_be_used_is_refused_with_its_field(linked, cli, table, field):
    name(linked, table)
    reply = refused(cli, "environment")
    assert f"[blueprint.coverage] in {linked / '.workbench.toml'} cannot be used: {field}: " in reply["message"]


def test_an_unknown_field_of_the_table_is_not_said_to_be_one_to_remove(linked, cli):
    name(linked, 'code = ["src"]\nomit = ["x"]\n')
    assert "omit: Extra inputs are not permitted" in refused(cli, "environment")["message"]


@pytest.mark.parametrize("field", ["tests", "leave_out"])
def test_an_empty_entry_among_the_tests_or_what_is_left_out_is_refused_with_its_field(linked, cli, field):
    name(linked, f'code = ["src"]\n{field} = [""]\n')
    assert f"cannot be used: {field}.0: " in refused(cli, "environment")["message"]


def test_an_entry_that_matches_no_file_is_refused_and_named(linked, cli):
    name(linked, 'code = ["src", "scr"]\ntests = ["test"]\nleave_out = ["*.lock"]\n')
    assert refused(cli, "not_found")["message"].endswith("names what no file git holds matches: scr, test.")


def test_a_damaged_links_file_stops_it(linked, cli):
    held = json.loads(links_file(linked, "D001").read_text())
    write_links(linked, "D001", json.dumps(held | {"state": "planned"}))
    refused_as_damaged(cli("coverage", "show"), "blueprint/auth/.links/D001.links.json")


def test_an_extra_argument_is_refused(linked, cli):
    code, reply = cli("coverage", "show", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")


def gaps(cli, *args: str) -> dict[str, list[tuple[int, int]]]:
    code, reply = cli("coverage", "gaps", *args)
    assert code == 0, reply
    assert reply["lines"] == sum(row["lines"] for row in reply["files"])
    return {row["file"]: [(of["start"], of["end"]) for of in row["stretches"]] for row in reply["files"]}


def test_gaps_gives_each_run_of_lines_no_unit_covers_over_the_blank_ones(linked, cli):
    # login, lines 4 and 5, is linked; check, at 8 and 9, is not, and neither is the import.
    assert gaps(cli) == {"src/login.py": [(1, 1), (8, 9)]}
    # Python gives the set of these four numbers as 8, 1, 4, 5.
    add(linked, "src/none.py", "a = 1\n\n\nb = 4\nc = 5\n\n\nd = 8\n")
    assert gaps(cli)["src/none.py"] == [(1, 8)]
    link(cli, anchors=[("src/login.py", 1, 9), ("src/none.py", 1, 8)])
    assert gaps(cli) == {}


def test_gaps_counts_the_lines_that_are_not_blank(linked, cli):
    add(linked, "src/none.py", "x = 1\n\n\ny = 2\n")
    assert {row["file"]: row["lines"] for row in cli("coverage", "gaps")[1]["files"]} == {
        "src/login.py": 3,
        "src/none.py": 2,
    }


def test_a_test_is_no_gap(linked, cli):
    add(linked, "tests/helper.py", "h = 1\n")
    assert "tests/helper.py" not in gaps(cli)


def test_gaps_since_a_commit_keeps_the_lines_changed_since_committed_or_not(linked, cli):
    start = commit(linked, "start")
    assert gaps(cli, "--since", start) == {}
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    add(linked, "src/new.py", "x = 1\n")
    commit(linked, "more")
    edit(linked, "src/login.py", "    return True", "    return False")
    assert gaps(cli, "--since", start) == {"src/login.py": [(2, 2), (10, 10)], "src/new.py": [(1, 1)]}
    # Its code only shifted, so the unit still covers it, and what the edit left as it was is not returned.
    assert gaps(cli)["src/login.py"] == [(1, 2), (9, 10)]


def test_gaps_since_a_commit_leaves_out_a_changed_line_a_unit_covers_and_a_blank_one(linked, cli):
    start = commit(linked, "start")
    add(linked, "src/new.py", "a = 1\n\nb = 2\nc = 3\n")
    link(cli, anchors=[("src/new.py", 4, 4)])
    [row] = cli("coverage", "gaps", "--since", start)[1]["files"]
    assert (row["file"], row["lines"], row["stretches"]) == ("src/new.py", 2, [{"start": 1, "end": 3}])


def test_gaps_since_a_commit_leaves_out_a_new_file_until_it_is_added_to_git(linked, cli):
    start = commit(linked, "start")
    (linked / "src" / "new.py").write_text("x = 1\n")
    assert gaps(cli, "--since", start) == {}
    git(linked, "add", "src/new.py")
    assert gaps(cli, "--since", start) == {"src/new.py": [(1, 1)]}


def test_gaps_since_a_commit_leaves_out_what_is_no_code(linked, cli):
    start = commit(linked, "start")
    add(linked, "tests/helper.py", "h = 1\n")
    add(linked, "README.md", "Text.\n")
    assert gaps(cli, "--since", start) == {}


def test_lines_removed_or_moved_with_a_renamed_file_are_no_change(linked, cli):
    start = commit(linked, "start")
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "src/signin.py", "import os\n", "")
    assert gaps(cli, "--since", start) == {}


def test_a_file_renamed_into_a_folder_of_its_old_name_keeps_to_its_own_changed_lines(linked, cli):
    add(linked, "src/tool", "".join(f"line {number}\n" for number in range(20)))
    start = commit(linked, "start")
    git(linked, "mv", "src/tool", "src/main")
    (linked / "src" / "tool").mkdir()
    git(linked, "mv", "src/main", "src/tool/main")
    add(linked, "src/tool/lib", "a = 1\nb = 2\nc = 3\n")
    edit(linked, "src/tool/main", "line 9\n", "line nine\n")
    assert gaps(cli, "--since", start) == {"src/tool/lib": [(1, 3)], "src/tool/main": [(10, 10)]}


def test_every_line_added_to_a_renamed_file_is_a_change_and_none_beside_one_removed(linked, cli):
    start = commit(linked, "start")
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "src/signin.py", "    return check(user)\n", "")
    edit(linked, "src/signin.py", "    return True\n", "    return True\n\n\nx = 1\ny = 2\nz = 3\n")
    assert gaps(cli, "--since", start) == {"src/signin.py": [(11, 13)]}


def test_gaps_since_a_branch_leaves_out_what_the_branch_got_after_this_one_left_it(linked, cli):
    commit(linked, "start")
    main = git(linked, "rev-parse", "--abbrev-ref", "HEAD")
    git(linked, "checkout", "-q", "-b", "feat")
    add(linked, "src/mine.py", "m = 1\n")
    commit(linked, "mine")
    git(linked, "checkout", "-q", main)
    edit(linked, "src/login.py", "    return True", "    return False")
    commit(linked, "theirs")
    git(linked, "checkout", "-q", "feat")
    assert gaps(cli, "--since", main) == {"src/mine.py": [(1, 1)]}


def test_what_git_is_set_to_print_changes_no_gap(linked, cli):
    start = commit(linked, "start")
    edit(linked, "src/login.py", "    return True", "    return False")
    git(linked, "config", "color.ui", "always")
    git(linked, "config", "diff.external", "false")
    git(linked, "config", "diff.context", "9")
    git(linked, "config", "diff.interHunkContext", "9")
    edit(linked, "src/login.py", "import os\n", "import re\n")
    assert gaps(cli, "--since", start) == {"src/login.py": [(1, 1), (9, 9)]}


@pytest.mark.parametrize("attribute", ["-diff", "binary", "diff=shorter"])
def test_what_gitattributes_says_of_the_diff_of_a_file_changes_no_gap(linked, cli, attribute):
    (linked / ".gitattributes").write_text(f"*.py {attribute}\n")
    git(linked, "config", "diff.shorter.textconv", "tail -n +3")
    start = commit(linked, "start")
    edit(linked, "src/login.py", "    return True", "    return False")
    assert gaps(cli, "--since", start) == {"src/login.py": [(9, 9)]}


def test_a_rename_is_seen_and_the_file_after_it_too_when_git_is_set_to_look_for_none(linked, cli):
    start = commit(linked, "start")
    git(linked, "config", "diff.renames", "false")
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "src/signin.py", "    return True", "    return False")
    add(linked, "src/zone.py", "z = 1\n")
    assert gaps(cli, "--since", start) == {"src/signin.py": [(9, 9)], "src/zone.py": [(1, 1)]}


def test_a_file_whose_name_reads_as_a_pattern_keeps_to_its_own_changed_lines(linked, cli):
    for file in ("src/[id].py", "src/i.py"):
        add(linked, file, "a = 1\nb = 2\n")
    start = commit(linked, "start")
    edit(linked, "src/[id].py", "a = 1", "a = 3")
    edit(linked, "src/i.py", "b = 2", "b = 3")
    assert gaps(cli, "--since", start) == {"src/[id].py": [(1, 1)], "src/i.py": [(2, 2)]}


@pytest.mark.parametrize("since", ["nowhere", "HEAD:src/login.py"])
def test_gaps_since_what_is_no_commit_is_refused(linked, cli, since):
    commit(linked, "start")
    code, reply = cli("coverage", "gaps", "--since", since)
    assert (code, reply["error"]) == (1, "not_found")


def test_gaps_since_a_commit_of_another_history_is_refused(linked, cli):
    other = git(linked, "commit-tree", "HEAD^{tree}", "-m", "unrelated")
    code, reply = cli("coverage", "gaps", "--since", other)
    assert (code, reply["error"]) == (1, "not_found")


@pytest.mark.parametrize("since", ["HEAD", "nowhere"])
def test_gaps_since_any_name_is_refused_in_a_shallow_clone(linked, tmp_path, cli, monkeypatch, since):
    commit(linked, "start")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{linked}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    code, reply = cli("coverage", "gaps", "--since", since)
    assert (code, reply["error"]) == (1, "environment")
    assert "git fetch --unshallow" in reply["hint"]


def test_gaps_with_no_code_named_is_refused_as_show_is(linked, cli):
    (linked / ".workbench.toml").write_text(PIN)
    code, reply = cli("coverage", "gaps")
    assert (code, reply["error"]) == (1, "not_allowed_now")


def test_gaps_takes_no_other_argument(linked, cli):
    assert cli("coverage", "gaps", "src")[1]["error"] == "invalid_input"


def test_gaps_stops_at_a_damaged_file(linked, cli):
    write_links(linked, "D002", "{")
    refused_as_damaged(cli("coverage", "gaps"), "blueprint/auth/.links/D002.links.json")
