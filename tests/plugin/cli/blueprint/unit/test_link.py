import json
import re
from pathlib import Path

import pytest

from blueprint.links import code as code_module
from tests.plugin.cli.blueprint.support import (
    UNIT,
    add_unit,
    code_fingerprint,
    commit_all,
    edit_record,
    links_file,
    lock_is_held,
    refused_as_damaged,
    unit_file,
    write_links,
)
from tests.plugin.cli.blueprint.unit.support import ANCHORED, LOGIN, TEST, linked, titled, wording


def test_link_marks_the_unit_implemented_with_its_wording_fingerprints_and_cited_wordings(billing, code, cli):
    cited = titled("Cites", statement="As [[D001]] and [[auth:D001]] say.")
    assert cli("unit", "create", "billing", "--kind", "C", stdin=cited)[0] == 0
    add_unit(code, "D001", id="D001", title=UNIT["title"], statement=UNIT["statement"], why=UNIT["why"])
    commit_all(code)
    sent = {
        "anchors": [{"file": "src/login.py", "start": 6, "end": 7}, {"file": "src/login.py", "start": 1, "end": 2}],
        "proofs": [{"file": "tests/test_login.py", "start": 1, "end": 2, "name": "test_login"}],
    }
    code_, reply = cli("unit", "link", "billing", "--unit", "C001", stdin=sent)
    assert code_ == 0, reply
    links = {
        "state": "implemented",
        "wording": wording(code, "C001", "auth/billing"),
        "anchors": [
            {
                "file": "src/login.py",
                "lines": 2,
                "fingerprint": code_fingerprint("def check(user):\n    return True\n"),
            },
            {
                "file": "src/login.py",
                "lines": 2,
                "fingerprint": code_fingerprint("def login(user):\n    return check(user)\n"),
            },
        ],
        "proofs": [
            {
                "file": "tests/test_login.py",
                "lines": 2,
                "name": "test_login",
                "fingerprint": code_fingerprint(TEST),
            }
        ],
        "references": {"auth:D001": wording(code, "D001"), "billing:D001": wording(code, "D001", "auth/billing")},
    }
    assert reply["unit"] == "C001"
    assert reply["links"] == links
    assert (reply["written"], reply["gaps"]) == (True, [])
    assert reply["folder"] == str(billing)
    assert linked(code, "C001", "auth/billing") == links
    _, validated = cli("record", "validate", "billing")
    assert [issue for issue in validated["issues"] if issue["kind"] == "links"] == []


def test_each_of_several_proofs_is_kept_with_its_lines_and_fingerprint(code, cli):
    first, last = TEST.splitlines(keepends=True)
    file = "tests/test_login.py"
    proofs = [{"file": file, "start": 1, "end": 2}, {"file": file, "start": 2, "end": 2}]
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": proofs})
    assert code_ == 0, reply
    kept = [(proof["file"], proof["lines"], proof["fingerprint"]) for proof in linked(code, "D001")["proofs"]]
    assert sorted(kept) == [(file, 1, code_fingerprint(last)), (file, 2, code_fingerprint(first + last))]


def three_folder(repo: Path) -> Path:
    return repo / "blueprint" / "auth"


def test_a_repeated_link_writes_nothing(code, cli):
    cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    path = links_file(code, "D001")
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert (code_, reply["written"]) == (0, False), reply
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_linking_again_replaces_the_anchors_and_proofs_the_unit_had(code, cli):
    with_proof = ANCHORED | {"proofs": [{"file": "tests/test_login.py", "start": 1, "end": 2}]}
    cli("unit", "link", "auth", "--unit", "D001", stdin=with_proof)
    moved = {"anchors": [{"file": "src/login.py", "start": 6, "end": 7}]}
    _, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=moved)
    assert [place["fingerprint"] for place in linked(code, "D001")["anchors"]] == [
        code_fingerprint("def check(user):\n    return True\n")
    ]
    assert linked(code, "D001")["proofs"] == []
    assert reply["written"] is True


def lines(start: int, end: int, file: str = "src/login.py") -> dict:
    return {"file": file, "start": start, "end": end}


def test_linking_again_where_the_code_shifted_in_its_file_writes_nothing(code, cli):
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)[0] == 0
    (code / "src" / "login.py").write_text("import os\n" + LOGIN)
    _, shown = cli("record", "show", "auth", "--unit", "D001", "--links")
    sent = {"anchors": shown["links"]["D001"]["anchors"]}
    assert sent["anchors"][0]["start"] == 2
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=sent)
    assert (code_, reply["written"]) == (0, False), reply


def test_a_unit_linked_with_no_proof_is_implemented_and_reported_as_a_gap(code, cli):
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert code_ == 0, reply
    assert (reply["links"]["state"], reply["gaps"]) == ("implemented", ["no_proof"])


def test_a_changed_line_gives_another_fingerprint(code, cli):
    first = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)[1]["links"]["anchors"][0]["fingerprint"]
    (code / "src" / "login.py").write_text(LOGIN.replace("check(user)", "check(user) "))
    _, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert reply["links"]["anchors"][0]["fingerprint"] != first
    assert reply["written"] is True


def test_a_fingerprint_reads_crlf_line_endings_as_lf(code, cli):
    first = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)[1]["links"]["anchors"][0]["fingerprint"]
    (code / "src" / "login.py").write_bytes(LOGIN.replace("\n", "\r\n").encode())
    _, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert reply["links"]["anchors"][0]["fingerprint"] == first


def test_a_final_newline_added_or_dropped_gives_another_fingerprint(code, cli):
    last = {"anchors": [{"file": "src/login.py", "start": 6, "end": 7}]}
    first = cli("unit", "link", "auth", "--unit", "D001", stdin=last)[1]["links"]["anchors"][0]["fingerprint"]
    (code / "src" / "login.py").write_text(LOGIN.removesuffix("\n"))
    _, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=last)
    assert reply["links"]["anchors"][0]["fingerprint"] != first


def test_a_cr_with_no_lf_after_it_counts_in_the_fingerprint(code, cli):
    (code / "src" / "login.py").write_bytes(b"a = 1\rb = 2\r")
    commit_all(code)
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": [lines(1, 1)]})
    assert code_ == 0, reply
    assert reply["links"]["anchors"][0]["fingerprint"] == code_fingerprint("a = 1\rb = 2\r")


def test_a_place_runs_from_the_root_wherever_the_command_is_run(code, cli, monkeypatch):
    monkeypatch.chdir(code / "src")
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert code_ == 0, reply
    assert reply["links"]["anchors"][0]["file"] == "src/login.py"


def test_lines_are_counted_as_git_counts_them_so_a_lone_cr_ends_no_line(code, cli):
    (code / "src" / "login.py").write_bytes(b"a = 1\rb = 2\r")
    commit_all(code)
    code_, reply = cli(
        "unit", "link", "auth", "--unit", "D001", stdin={"anchors": [{"file": "src/login.py", "start": 2, "end": 2}]}
    )
    assert code_ == 1
    assert "src/login.py has 1 lines" in reply["message"]


def test_lines_that_stand_twice_in_their_file_are_refused_until_widened(code, cli):
    (code / "src" / "login.py").write_text(LOGIN + "\n\ndef logout(user):\n    return check(user)\n")
    commit_all(code)
    once = {"anchors": [{"file": "src/login.py", "start": 2, "end": 2}]}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=once)
    assert code_ == 1
    assert "src/login.py lines 2 to 2 also stand at lines 11 to 11" in reply["message"]
    copy = {"anchors": [{"file": "src/login.py", "start": 11, "end": 11}]}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=copy)
    assert code_ == 1
    assert "src/login.py lines 11 to 11 also stand at lines 2 to 2" in reply["message"]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)[0] == 0


@pytest.mark.parametrize("kind", ["anchors", "proofs"])
def test_a_place_in_a_links_folder_is_refused(code, cli, kind):
    place = {"file": "blueprint/auth/.links/D002.links.json", "start": 1, "end": 2}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {kind: [place]})
    assert code_ == 1
    assert f"{kind}.0: blueprint/auth/.links/D002.links.json is in a .links folder" in reply["message"]
    assert "outside a .links folder" in reply["hint"]


@pytest.mark.parametrize(
    ("place", "problem"),
    [
        ({"file": "src/new.py", "start": 1, "end": 1}, "anchors.0: src/new.py is not a file git holds"),
        ({"file": "src", "start": 1, "end": 1}, "anchors.0: src is not a file git holds"),
        ({"file": "src/*.py", "start": 1, "end": 1}, "anchors.0: src/*.py is not a file git holds"),
        ({"file": "src/login.py", "start": 7, "end": 8}, "src/login.py has 7 lines, so lines 7 to 8"),
        ({"file": "src/login.py", "start": 3, "end": 5}, "src/login.py lines 3 to 5 are empty"),
    ],
)
def test_an_anchor_that_is_no_real_code_is_refused_with_a_hint_and_nothing_is_written(code, cli, place, problem):
    (code / "src" / "new.py").write_text("x = 1\n")
    before = linked(code, "D001")
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": [place]})
    assert (code_, reply["error"]) == (1, "invalid_input"), reply
    assert problem in reply["message"]
    assert "a file git holds" in reply["hint"]
    assert linked(code, "D001") == before


def test_a_proof_is_checked_like_an_anchor(code, cli):
    sent = ANCHORED | {"proofs": [{"file": "tests/test_login.py", "start": 2, "end": 9}]}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=sent)
    assert code_ == 1
    assert "proofs.0: tests/test_login.py has 2 lines" in reply["message"]


def test_every_place_at_fault_is_named_also_after_a_good_one(code, cli):
    good, far = ANCHORED["anchors"][0], {"file": "src/login.py", "start": 7, "end": 9}
    sent = {"anchors": [good, far, far | {"end": 8}], "proofs": [good, far]}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=sent)
    assert code_ == 1
    named = re.findall(r"(?:anchors|proofs)\.\d", reply["message"])
    assert named == ["anchors.1", "anchors.2", "proofs.1"]


DECORATED = """\
@pytest.mark.slow
@pytest.mark.parametrize(
    "user",
    ["ann", "bob"],
)
def test_login(user):
    assert login(user)
@pytest.mark.slow
def test_logout():
    assert logout()
def test_check():
    assert check()

@pytest.mark.slow

def test_late():
    assert late()
class TestLogin:
    @pytest.mark.slow
    def test_again(self):
        assert login("ann")
"""


def test_a_proof_that_leaves_out_its_decorators_is_refused_with_the_line_it_starts_at(code, cli):
    (code / "tests" / "test_login.py").write_text(DECORATED)
    cut = [((6, 7), 1), ((2, 7), 1), ((9, 10), 8), ((20, 21), 19)]
    places = [{"file": "tests/test_login.py", "start": start, "end": end} for (start, end), _ in cut]
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": places})
    assert (code_, reply["error"]) == (1, "invalid_input")
    for index, ((start, end), first) in enumerate(cut):
        told = f"lines {start} to {end} leave out the decorators above them: start at line {first}"
        assert f"proofs.{index}: tests/test_login.py {told}" in reply["message"]
    assert "a proof starts at its test's first decorator" in reply["hint"]
    # An anchor may be the function alone.
    assert cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": places})[0] == 0
    whole = [{"file": "tests/test_login.py", "start": a, "end": b} for a, b in ((1, 7), (8, 10), (11, 12), (16, 17))]
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": whole})
    assert code_ == 0, reply


def test_a_proof_that_ends_before_its_test_is_refused_with_a_line_it_leaves_out(code, cli):
    next_method = "    def test_third(self):\n        assert login('cid')\n"
    (code / "tests" / "test_login.py").write_text(DECORATED + next_method)
    cut = [((1, 6), 7), ((6, 6), 7), ((8, 9), 10), ((18, 20), 21), ((19, 20), 21)]
    places = [{"file": "tests/test_login.py", "start": start, "end": end} for (start, end), _ in cut]
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": places})
    assert (code_, reply["error"]) == (1, "invalid_input")
    for index, ((start, end), more) in enumerate(cut):
        told = f"lines {start} to {end} end before the test does: line {more} is still part of it"
        assert f"proofs.{index}: tests/test_login.py {told}" in reply["message"]
    assert "ends where the test does" in reply["hint"]
    # An anchor may be a part of a function.
    assert cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": places})[0] == 0
    whole = [{"file": "tests/test_login.py", "start": a, "end": b} for a, b in ((1, 7), (11, 12), (19, 21))]
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": whole})
    assert code_ == 0, reply


@pytest.mark.parametrize("closing", ["])", "})", '], ids=["a"])', "}, ids=str)", "}.items())", ")\n"])
def test_a_decorator_over_several_lines_is_seen_however_it_ends_and_from_an_empty_line_below_it(code, cli, closing):
    # The last case has an empty line below the decorator, at which the proof starts.
    test = f"@pytest.mark.parametrize('a', wrapped(\n    1,\n{closing}\ndef test_one(a):\n    assert a\n"
    (code / "tests" / "test_login.py").write_text(test)
    place = {"file": "tests/test_login.py", "start": 4, "end": len(test.splitlines())}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": [place]})
    assert (code_, reply["error"]) == (1, "invalid_input")
    assert "leave out the decorators above them: start at line 1" in reply["message"]


@pytest.mark.parametrize(
    ("text", "start"),
    [
        ("@Nested inner class Login {\n    @Test fun one() {\n    }\n}\n", 2),
        ("@Test fun one() {\n}\nfun two() {\n}\n", 3),
    ],
)
def test_a_line_that_begins_with_an_at_sign_and_opens_other_code_is_no_decorator_of_the_test(code, cli, text, start):
    # As in Kotlin: the class around the test, and the test before it.
    (code / "tests" / "test_login.py").write_text(text)
    place = {"file": "tests/test_login.py", "start": start, "end": start + 1}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": [place]})
    assert code_ == 0, reply


def test_a_proof_that_ends_halfway_through_the_body_before_an_empty_line_is_refused(code, cli):
    (code / "tests" / "test_login.py").write_text("def test_one():\n    a = login('ann')\n\n    assert a\n")
    place = {"file": "tests/test_login.py", "start": 1, "end": 2}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": [place]})
    assert (code_, reply["error"]) == (1, "invalid_input")
    assert "lines 1 to 2 end before the test does: line 4 is still part of it" in reply["message"]


def test_a_whole_proof_that_starts_at_an_empty_line_is_linked_also_when_another_test_follows(code, cli):
    one = "    def test_one(self):\n        assert login('ann')\n"
    two = "    def test_two(self):\n        assert login('bob')\n"
    (code / "tests" / "test_login.py").write_text(f"class TestLogin:\n\n{one}\n{two}")
    place = {"file": "tests/test_login.py", "start": 2, "end": 4}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED | {"proofs": [place]})
    assert code_ == 0, reply


def test_a_tracked_file_deleted_from_the_working_tree_is_refused(code, cli):
    (code / "src" / "login.py").unlink()
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert code_ == 1
    assert "src/login.py is not a file in the working tree" in reply["message"]


@pytest.mark.parametrize(
    ("sent", "problem"),
    [
        ({"anchors": []}, "anchors: List should have at least 1 item"),
        ({"proofs": []}, "anchors: Field required"),
        ({"anchors": [{"file": "/etc/passwd", "start": 1, "end": 1}]}, "anchors.0.file"),
        ({"anchors": [{"file": "../x.py", "start": 1, "end": 1}]}, "anchors.0.file"),
        ({"anchors": [{"file": "src/login.py", "start": 0, "end": 1}]}, "anchors.0.start"),
        ({"anchors": [{"file": "src/login.py", "start": 2, "end": 1}]}, "end comes before start"),
        ({"anchors": [{"file": "a.py", "start": 1, "end": 1, "fingerprint": "0123456789abcdef"}]}, "fingerprint"),
        ({"anchors": [{"file": "a.py", "start": 1, "end": 1}] * 2}, "a.py lines 1 to 1 are given twice"),
        (ANCHORED | {"proofs": [{"file": "b.py", "start": 1, "end": 1}] * 2}, "b.py lines 1 to 1 are given twice"),
    ],
)
def test_links_that_do_not_fit_the_schema_are_refused(code, cli, sent, problem):
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=sent)
    assert (code_, reply["error"]) == (1, "invalid_input"), reply
    assert problem in reply["message"]
    assert "link_schema" in reply["hint"]


def test_a_place_given_twice_under_two_names_is_refused(code, cli):
    sent = {"anchors": [lines(1, 2) | {"name": name} for name in ("login", "sign in")]}
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=sent)
    assert (code_, reply["error"]) == (1, "invalid_input"), reply
    assert "src/login.py lines 1 to 2 are given twice" in reply["message"]


def test_a_rejected_approach_is_not_linked(code, cli):
    code_, reply = cli("unit", "link", "auth", "--unit", "R001", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "invalid_input")
    assert "a rejected approach, which no code carries out" in reply["message"]


def test_a_unit_of_a_system_is_linked_and_gets_its_links_file_then(code, repo, cli):
    edit_record(repo, types=["system"])
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert code_ == 0, reply
    assert linked(repo, "D001")["state"] == "implemented"


def test_a_missing_unit_is_not_found(code, cli):
    code_, reply = cli("unit", "link", "auth", "--unit", "D009", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_found")
    assert "D001, D002, R001" in reply["hint"]


def test_a_damaged_unit_is_repaired_before_it_is_linked(code, cli):
    unit_file(code, "D001").write_text(json.dumps({"id": "D001"} | UNIT | {"why": ""}))
    refused_as_damaged(cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED), "blueprint/auth/D001.json")


def cites(repo: Path, unit: str, *targets: str) -> None:
    # Written by hand, as a file changed outside the CLI may be: the CLI would refuse a link that names no unit.
    path = unit_file(repo, unit)
    path.write_text(json.dumps(json.loads(path.read_text()) | {"why": f"As {' and '.join(targets)} say."}))


def test_a_damaged_cited_unit_is_repaired_first(code, cli):
    cites(code, "D002", "[[D001]]")
    unit_file(code, "D001").write_text("{")
    code_, reply = cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_allowed_now")
    assert "auth:D001: its file is damaged" in reply["message"]
    assert "`blueprint record validate auth`" in reply["hint"]
    assert "unit link" not in reply["hint"].removesuffix(" Then link it again.")


def test_each_cited_unit_that_cannot_be_read_gets_the_fix_for_its_own_cause(billing, code, cli):
    cites(code, "D002", "[[D009]]", "[[billing:D001]]")
    (billing / "D001.json").write_text("{")
    code_, reply = cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_allowed_now"), reply
    assert "`blueprint unit revise auth --unit D002`" in reply["hint"]
    assert "`blueprint record validate billing`" in reply["hint"]


@pytest.mark.parametrize(
    ("target", "problem"),
    [
        ("[[D009]]", "auth:D009: the record 'auth' has no unit D009"),
        ("[[nobody:D001]]", "nobody:D001: there is no record named 'nobody'"),
    ],
)
def test_a_citation_of_no_unit_is_fixed_by_revising_the_unit_and_then_it_links(code, cli, target, problem):
    cites(code, "D002", "[[D001]]", target)
    code_, reply = cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_allowed_now")
    assert problem in reply["message"]
    assert "`blueprint unit revise auth --unit D002`" in reply["hint"]
    # The fix the hint names leads out of the refusal, not back to it.
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them", of="D001"))[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)[0] == 0


def test_a_citation_of_a_unit_another_record_lacks_is_refused_though_the_citing_record_has_its_number(
    billing, code, cli
):
    cites(code, "D001", "[[billing:D002]]")
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_allowed_now"), reply
    assert "billing:D002: the record 'billing' has no unit D002" in reply["message"]
    assert "`blueprint unit revise auth --unit D001`" in reply["hint"]


def test_a_citation_of_a_short_name_two_records_share_is_left_to_the_user(billing, code, cli):
    edit_record(code, types=["code"])
    assert cli("unit", "create", "auth", "--kind", "C", stdin=titled("Cites", why="As [[billing:D001]] says."))[0] == 0
    twin = code / "blueprint" / "auth" / "elsewhere" / "billing"
    twin.mkdir(parents=True)
    (twin / "record.json").write_text("{}")
    code_, reply = cli("unit", "link", "auth", "--unit", "C001", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "not_allowed_now"), reply
    assert "billing:D001: 2 records are named 'billing'" in reply["message"]
    assert reply["hint"].startswith("Tell the user that a short name is unique")
    assert "all but one of those records have to be renamed by hand" in reply["hint"]


def test_a_failing_git_is_refused_as_the_environment(auth, cli):
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    code_, reply = cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert (code_, reply["error"]) == (1, "environment")
    assert "git could not tell which files it holds" in reply["message"]


def test_a_symlink_git_holds_is_no_file_to_anchor(code, cli):
    (code / "src" / "alias.py").symlink_to("login.py")
    commit_all(code)
    code_, reply = cli(
        "unit", "link", "auth", "--unit", "D001", stdin={"anchors": [{"file": "src/alias.py", "start": 1, "end": 1}]}
    )
    assert (code_, reply["error"]) == (1, "invalid_input")
    assert "src/alias.py is not a file in the working tree" in reply["message"]


def test_a_unit_removed_from_a_links_file_by_linking_again_after_its_citation_is_revised(code, cli):
    # The way out the remove refusal names, followed to the end: revise the citation away, link again, remove.
    cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them", of="D001", why="As [[R001]] says."))
    cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)
    cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them", of="D001"))
    commit_all(code)
    code_, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert (code_, reply["error"]) == (1, "not_allowed_now")
    assert "auth/.links/D002.links.json names auth:R001" in reply["message"]
    assert "`blueprint unit link <short_name> --unit <number>`" in reply["hint"]
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)[1]["links"]["references"] == {}
    commit_all(code)
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0


def test_a_links_file_whose_unit_has_no_code_any_more_is_removed_by_the_user_and_then_the_unit_it_names(code, cli):
    # The other way out: with nothing to anchor, the unit cannot be linked again.
    cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them", why="As [[R001]] says."))
    cli("unit", "link", "auth", "--unit", "D002", stdin=ANCHORED)
    cli("unit", "revise", "auth", "--unit", "D002", stdin=titled("Hash them"))
    commit_all(code)
    _, reply = cli("unit", "remove", "auth", "--unit", "R001")
    assert "or its unit has no code any more, tell the user to remove the file with `git rm`" in reply["hint"]
    links_file(code, "D002").unlink()
    commit_all(code)
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0


def test_link_writes_a_links_file_that_is_missing_or_damaged_while_another_unit_is_damaged(code, cli):
    write_links(code, "D002", '{"state": "verified"}')
    unit_file(code, "R001").write_text("{")
    for unit in ("D001", "D002"):
        code_, reply = cli("unit", "link", "auth", "--unit", unit, stdin=ANCHORED)
        assert (code_, reply["written"]) == (0, True), reply
    _, validated = cli("record", "validate", "auth")
    assert [issue for issue in validated["issues"] if issue["kind"] == "links"] == []


def test_a_damaged_links_file_is_reported_with_what_it_holds_and_unit_link_as_its_fix(code, cli):
    write_links(code, "D001", '{"state": "verified"}')
    _, validated = cli("record", "validate", "auth")
    [issue] = [issue for issue in validated["issues"] if issue["kind"] == "links"]
    assert (issue["damaged"], issue["content"]) == (True, {"state": "verified"})
    assert issue["fix"].startswith("`blueprint unit link auth --unit D001` writes it anew when the unit has code")
    assert "tell the user to remove .links/D001.links.json" in issue["fix"]


def test_the_fix_of_a_damaged_links_file_says_that_a_unit_with_no_code_yet_needs_none(code, cli):
    write_links(code, "D001", "{}")
    _, validated = cli("record", "validate", "auth")
    [issue] = [issue for issue in validated["issues"] if issue["kind"] == "links"]
    assert "With no code yet, it needs no links file: tell the user to remove" in issue["fix"]


def test_link_holds_the_records_lock(code, cli, monkeypatch):
    held = []
    real = code_module.problems

    def checking(*args):
        held.append(lock_is_held(three_folder(code)))
        return real(*args)

    monkeypatch.setattr(code_module, "problems", checking)
    cli("unit", "link", "auth", "--unit", "D001", stdin=ANCHORED)
    assert held == [True]
