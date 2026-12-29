import json
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import LINK, TEST, commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import UNIT, links_file, unit_file

PROVEN = {
    "claim": "login checks",
    "mark": "proven",
    "anchors": ["A1"],
    "proofs": [{"proof": "P1", "breaks": "return None in login"}],
}
UNPROVEN = {"claim": "login checks", "mark": "unproven", "anchors": ["A1"], "note": "No test logs in."}


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth with D001 linked to login and its test, D002 planned and R001; all committed.
    return linked_repo(repo, cli)


def show(cli, *args: str) -> dict:
    code, reply = cli("verify", "show", *args)
    assert code == 0, reply
    return reply


def judged(cli, *claims: dict, unit: str = "D001") -> dict:
    [seen] = show(cli, "auth", "--unit", unit)["units"]
    return {"unit": f"auth:{unit}", "seen": seen["seen"], "claims": list(claims) or [PROVEN]}


def judge(cli, *units: dict) -> dict:
    code, reply = cli("verify", "judge", stdin={"units": list(units)})
    assert code == 0, reply
    return reply


def refused(cli, *units: dict) -> dict:
    code, reply = cli("verify", "judge", stdin={"units": list(units)})
    assert code == 1
    return reply


def state(repo: Path, unit: str = "D001") -> str:
    return json.loads(links_file(repo, unit).read_text())["state"]


def test_schema_returns_the_form_and_what_each_word_means(cli):
    code, reply = cli("verify", "schema")
    assert code == 0
    assert "seen" in reply["schema"]["$defs"]["Verification"]["properties"]
    assert list(reply["marks"]) == ["proven", "unproven", "unanchored", "broken", "not_code"]
    assert list(reply["verdicts"]) == ["broken", "wrong_link", "unproven", "verified"]


def test_show_names_the_units_that_wait_and_no_planned_stale_or_verified_one(linked, cli):
    assert show(cli)["waiting"] == {"auth": ["D001"]}
    judge(cli, judged(cli))
    assert show(cli)["waiting"] == {}
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert show(cli)["waiting"] == {}


def test_show_gives_each_unit_with_the_text_of_its_places_and_not_what_they_were_linked_for(linked, cli):
    [unit] = show(cli, "auth")["units"]
    assert (unit["unit"], unit["title"], unit["statement"]) == ("auth:D001", UNIT["title"], UNIT["statement"])
    assert unit["anchors"] == {"A1": {"at": "src/login.py:4-5", "text": "def login(user):\n    return check(user)\n"}}
    assert unit["proofs"] == {"P1": {"at": "tests/test_login.py:1-2", "text": TEST}}
    assert "why" not in unit


def test_show_gives_the_wording_of_the_units_it_cites(linked, cli):
    fields = UNIT | {"title": "Two", "statement": "As [[D001]]."}
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=fields)[0] == 0
    link = {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    [unit] = show(cli, "auth", "--unit", "D002")["units"]
    assert unit["cites"] == {"auth:D001": {"title": UNIT["title"], "statement": UNIT["statement"]}}


def test_show_finds_code_that_shifted_and_code_that_moved_to_another_file(linked, cli):
    (linked / "src" / "login.py").write_text("# new\n" + (linked / "src" / "login.py").read_text())
    git(linked, "mv", "tests/test_login.py", "tests/test_signin.py")
    [unit] = show(cli, "auth")["units"]
    assert unit["anchors"]["A1"] == {"at": "src/login.py:5-6", "text": "def login(user):\n    return check(user)\n"}
    assert unit["proofs"]["P1"]["at"] == "tests/test_signin.py:1-2"


@pytest.mark.parametrize(("unit", "why"), [("D002", "auth:D002 is not linked"), ("D001", "auth:D001 is stale")])
def test_show_refuses_a_unit_that_is_not_linked_or_is_stale(linked, cli, unit, why):
    edit(linked, "src/login.py", "return check(user)", "return None")
    code, reply = cli("verify", "show", "auth", "--unit", unit)
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert why in reply["message"]


def test_show_needs_a_record_for_a_unit(linked, cli):
    code, reply = cli("verify", "show", "--unit", "D001")
    assert (code, reply["error"]) == (1, "invalid_input")


def test_a_unit_whose_every_claim_is_proven_is_recorded_as_verified_and_a_repeat_writes_nothing(linked, cli):
    [unit] = judge(cli, judged(cli))["units"]
    assert (unit["verdict"], unit["state"], unit["written"]) == ("verified", "verified", True)
    assert state(linked) == "verified"
    [unit] = judge(cli, judged(cli))["units"]
    assert (unit["verdict"], unit["written"]) == ("verified", False)


def test_the_judgement_can_be_in_a_file(linked, cli, tmp_path):
    file = tmp_path / "judgement.json"
    file.write_text(json.dumps({"units": [judged(cli)]}))
    code, reply = cli("verify", "judge", "--from", str(file))
    assert (code, reply["units"][0]["verdict"]) == (0, "verified")


def test_a_unit_with_a_claim_no_test_proves_stays_implemented(linked, cli):
    # Its test is used by the other claim, so the link is right.
    reply = judge(cli, judged(cli, PROVEN, UNPROVEN | {"claim": "never logs"}))
    [unit] = reply["units"]
    assert (unit["verdict"], unit["state"], unit["written"], unit["idle"]) == ("unproven", "implemented", False, [])
    assert unit["open"] == [{"claim": "never logs", "mark": "unproven", "note": "No test logs in."}]
    assert reply["to_fix"] == []
    assert state(linked) == "implemented"


def test_a_proof_that_catches_only_some_ways_the_claim_can_break_is_no_mistake_of_the_link(linked, cli):
    [unit] = judge(cli, judged(cli, UNPROVEN | {"proofs": PROVEN["proofs"]}))["units"]
    assert (unit["verdict"], unit["idle"], unit["state"]) == ("unproven", [], "implemented")


@pytest.mark.parametrize(
    ("claim", "verdict", "idle"),
    [
        (UNPROVEN, "wrong_link", ["P1"]),
        (PROVEN | {"anchors": []}, "wrong_link", ["A1"]),
        ({"claim": "x", "mark": "unanchored", "note": "Nothing."}, "wrong_link", ["A1", "P1"]),
        ({"claim": "x", "mark": "broken", "anchors": ["A1"], "note": "It returns."}, "broken", ["P1"]),
    ],
)
def test_a_unit_whose_link_or_code_is_wrong_is_to_be_fixed(linked, cli, claim, verdict, idle):
    reply = judge(cli, judged(cli, claim))
    [unit] = reply["units"]
    assert (unit["verdict"], unit["idle"], unit["state"]) == (verdict, idle, "implemented")
    assert reply["to_fix"] == ["auth:D001"]


def test_a_claim_no_code_could_carry_does_not_hold_a_unit_back(linked, cli):
    [unit] = judge(cli, judged(cli, PROVEN, {"claim": "who may ask", "mark": "not_code", "note": "People."}))["units"]
    assert (unit["verdict"], unit["open"]) == ("verified", [])


def test_a_verified_unit_judged_otherwise_is_implemented_again(linked, cli):
    judge(cli, judged(cli))
    [unit] = judge(cli, judged(cli, UNPROVEN))["units"]
    assert (unit["state"], unit["written"]) == ("implemented", True)
    assert state(linked) == "implemented"


def test_a_unit_verified_where_its_code_shifted_is_not_stale(linked, cli):
    (linked / "src" / "login.py").write_text("# new\n" + (linked / "src" / "login.py").read_text())
    commit(linked, "shift")
    judge(cli, judged(cli))
    commit(linked, "verify")
    assert json.loads(links_file(linked, "D001").read_text())["anchors"][0]["start"] == 5
    assert cli("links", "check")[1]["stale"] == []


def test_a_verified_unit_goes_stale_and_is_implemented_once_linked_again(linked, cli):
    judge(cli, judged(cli))
    commit(linked, "verify")
    edit(linked, "src/login.py", "return check(user)", "return check(user) or None")
    assert [unit["state"] for unit in cli("links", "check")[1]["stale"]] == ["verified"]
    link = {"anchors": [{"file": "src/login.py", "start": 4, "end": 5}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    assert state(linked) == "implemented"


def test_linking_a_verified_unit_to_the_same_code_and_tests_keeps_it_verified(linked, cli):
    judge(cli, judged(cli))
    link = {
        "anchors": [{"file": "src/login.py", "start": 4, "end": 5, "name": "another name"}],
        "proofs": [{"file": "tests/test_login.py", "start": 1, "end": 2}],
    }
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    assert state(linked) == "verified"
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link | {"proofs": []})[0] == 0
    assert state(linked) == "implemented"


def test_a_judgement_of_what_stood_there_before_is_refused(linked, cli):
    sent = judged(cli)
    edit(linked, "src/login.py", "    return True", "    return False")
    link = {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    reply = refused(cli, sent)
    assert reply["error"] == "not_allowed_now"
    assert "auth:D001 is not as `verify show` gave it" in reply["message"]


@pytest.mark.parametrize("change", ["a proof", "a cited unit", "the unit"])
def test_what_was_seen_changes_with_all_that_was_shown(linked, cli, change):
    cites = UNIT | {"title": "Two", "statement": "As [[D001]]."}
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=cites)[0] == 0
    link = {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}], "proofs": [LINK["proofs"][0]]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    sent = judged(cli, unit="D002")
    if change == "a proof":
        edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    elif change == "a cited unit":
        assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"title": "Reworded"})[0] == 0
    else:
        assert cli("unit", "revise", "auth", "--unit", "D002", stdin=cites | {"title": "Three"})[0] == 0
    assert "auth:D002 is stale" in refused(cli, sent)["message"]
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    assert "auth:D002 is not as `verify show` gave it" in refused(cli, sent)["message"]


def test_one_refused_unit_keeps_a_proven_one_from_being_recorded(linked, cli):
    refused(cli, judged(cli), {"unit": "auth:D002", "seen": "x", "claims": [PROVEN]})
    assert state(linked) == "implemented"


def test_a_claim_with_no_anchor_makes_the_link_wrong_though_every_place_is_used(linked, cli):
    unanchored = {"claim": "logs out", "mark": "unanchored", "note": "Nothing does."}
    [unit] = judge(cli, judged(cli, PROVEN, unanchored))["units"]
    assert (unit["verdict"], unit["idle"]) == ("wrong_link", [])


def test_every_fault_of_every_unit_is_told_at_once_and_nothing_is_recorded(linked, cli):
    wrong = PROVEN | {"anchors": ["P1", "A7"]}
    planned = {"unit": "auth:D002", "seen": "x", "claims": [PROVEN]}
    reply = refused(cli, judged(cli, wrong), planned)
    assert "auth:D001 has no A7" in reply["message"]
    assert "auth:D001: P1 is no anchor" in reply["message"]
    assert "auth:D002 is not linked" in reply["message"]
    assert state(linked) == "implemented"


def test_the_table_has_a_row_for_each_unit_with_what_is_missing(linked, cli):
    table = judge(cli, judged(cli, UNPROVEN | {"note": "a | b"}))["table"].splitlines()
    assert table[2:] == ["| auth:D001 | wrong link | no claim uses P1; login checks: a \\| b |"]


def test_a_faulty_file_makes_the_reply_partial_and_the_unit_is_still_verified(linked, cli):
    unit_file(linked, "R001").write_text("not json")
    reply = judge(cli, judged(cli))
    assert (reply["status"], set(reply["faulty"])) == ("partial", {"auth:R001"})
    assert state(linked) == "verified"


@pytest.mark.parametrize("words", [("verify", "schema", "x"), ("verify", "judge", "x"), ("verify", "show", "a", "b")])
def test_an_extra_argument_is_refused(linked, cli, words):
    assert cli(*words)[1]["error"] == "invalid_input"
