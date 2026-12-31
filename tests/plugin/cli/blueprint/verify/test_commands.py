import json
from pathlib import Path

import pytest

from blueprint.links.model import LinksFile
from blueprint.links import linking
from tests.plugin.cli.blueprint.links.support import LINK, TEST, commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import (
    AUTH,
    UNIT,
    links_file,
    lock_is_held,
    refused_as_damaged,
    unit_file,
)

PROVEN = {
    "claim": "login checks",
    "mark": "proven",
    "anchors": ["A1"],
    "proofs": [{"proof": "P1", "breaks": "return None in login"}],
}
UNPROVEN = {"claim": "login checks", "mark": "unproven", "anchors": ["A1"], "note": "No test logs in."}
UNLINKED = {"claim": "never logs", "mark": "unlinked", "anchors": ["A1"], "note": "test_quiet in test_login.py does."}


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
    assert list(reply["marks"]) == [
        "proven",
        "unlinked",
        "unproven",
        "needs_no_test",
        "unanchored",
        "broken",
        "not_code",
    ]
    assert list(reply["verdicts"]) == ["broken", "wrong_link", "unproven", "verified"]
    assert all([*reply["marks"].values(), *reply["verdicts"].values()])


def test_the_schema_says_of_each_word_its_own_meaning_and_how_long_a_text_may_be(cli):
    _, reply = cli("verify", "schema")
    meant = {
        "proven": "A proof would fail if the claim stopped being true",
        "unlinked": "tests that are not linked would together catch every one",
        "unproven": "no test would catch, linked or not",
        "needs_no_test": "no test is worth asking for",
        "unanchored": "none of the anchors does",
        "broken": "does something else than the claim says",
        "not_code": "No code could",
    }
    assert {word for word, about in reply["marks"].items() if meant[word] in about} == set(meant)
    meant = {
        "broken": "not what the linked code does",
        "wrong_link": "its test is not linked",
        "unproven": "a claim has no proof",
        "verified": "Every claim that code could carry is proven, or needs no test",
    }
    assert {word for word, about in reply["verdicts"].items() if meant[word] in about} == set(meant)
    claim = reply["schema"]["$defs"]["Claim"]["properties"]
    assert (claim["claim"]["maxLength"], claim["note"]["anyOf"][0]["maxLength"]) == (160, 500)
    assert reply["schema"]["$defs"]["Proof"]["properties"]["breaks"]["maxLength"] == 160


def test_a_note_has_at_most_500_characters_in_one_line(linked, cli):
    for note in ("x" * 501, "one\ntwo"):
        reply = refused(cli, judged(cli, UNPROVEN | {"note": note}))
        assert reply["error"] == "invalid_input"
        assert "one visible line of at most 500 characters" in reply["message"]
    note = "x" * 500
    assert judge(cli, judged(cli, UNPROVEN | {"note": note}))["units"][0]["open"][0]["note"] == note


def test_show_names_the_units_that_wait_and_no_planned_stale_or_verified_one(linked, cli):
    assert show(cli)["waiting"] == {"auth": ["D001"]}
    judge(cli, judged(cli))
    assert show(cli)["waiting"] == {}
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert show(cli)["waiting"] == {}


def test_an_implemented_unit_that_went_stale_does_not_wait(linked, cli):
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


def test_show_gives_the_wording_of_each_of_several_units_it_cites(linked, cli):
    fields = UNIT | {"title": "Two", "statement": "As [[D001]] and [[R001]]."}
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=fields)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    [unit] = show(cli, "auth", "--unit", "D002")["units"]
    assert list(unit["cites"]) == ["auth:D001", "auth:R001"]


def test_show_gives_the_wording_of_a_unit_cited_in_another_record(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    fields = UNIT | {"title": "Paid", "statement": "As [[auth:D001]]."}
    assert cli("unit", "create", "billing", "--kind", "D", stdin=fields)[0] == 0
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    [unit] = show(cli, "billing")["units"]
    assert unit["cites"] == {"auth:D001": {"title": UNIT["title"], "statement": UNIT["statement"]}}


def test_show_finds_code_that_shifted_and_code_that_moved_to_another_file(linked, cli):
    (linked / "src" / "login.py").write_text("# new\n" + (linked / "src" / "login.py").read_text())
    git(linked, "mv", "tests/test_login.py", "tests/test_signin.py")
    [unit] = show(cli, "auth")["units"]
    assert unit["anchors"]["A1"] == {"at": "src/login.py:5-6", "text": "def login(user):\n    return check(user)\n"}
    assert unit["proofs"]["P1"] == {"at": "tests/test_signin.py:1-2", "text": TEST}


def test_show_gives_the_text_of_a_place_that_is_not_utf_8(linked, cli):
    (linked / "src" / "login.py").write_bytes(b"name = '\xe9'\n")
    link = {"anchors": [{"file": "src/login.py", "start": 1, "end": 1}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    [unit] = show(cli, "auth", "--unit", "D002")["units"]
    assert unit["anchors"]["A1"]["text"] == "name = '\ufffd'\n"


@pytest.mark.parametrize(
    ("unit", "why"),
    [
        ("D002", "auth:D002 is not linked: sync links a decision or a constraint first"),
        ("D001", "auth:D001 is stale: sync links it again first"),
    ],
)
def test_show_refuses_a_unit_that_is_not_linked_or_is_stale(linked, cli, unit, why):
    edit(linked, "src/login.py", "return check(user)", "return None")
    code, reply = cli("verify", "show", "auth", "--unit", unit)
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert why in reply["message"]


def test_show_names_each_unit_that_cannot_be_judged_beside_one_that_can(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Three"})[0] == 0
    code, reply = cli("verify", "show", "auth", "--unit", "D001", "--unit", "D002", "--unit", "D003")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth:D002 is not linked" in reply["message"]
    assert "auth:D003 is not linked" in reply["message"]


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
    assert (unit["verdict"], unit["state"], unit["written"], unit["idle"]) == ("unproven", "implemented", True, [])
    assert unit["open"] == [{"claim": "never logs", "mark": "unproven", "note": "No test logs in."}]
    assert reply["to_fix"] == []
    assert state(linked) == "implemented"


def test_a_proof_that_catches_only_some_ways_the_claim_can_break_is_no_mistake_of_the_link(linked, cli):
    [unit] = judge(cli, judged(cli, UNPROVEN | {"proofs": PROVEN["proofs"]}))["units"]
    assert (unit["verdict"], unit["idle"], unit["state"]) == ("unproven", [], "implemented")


def found_unproven(cli) -> None:
    # The link of D001 is right, and two of its claims have no proof.
    people = {"claim": "who may ask", "mark": "not_code", "note": "People."}
    unproven = [UNPROVEN | {"claim": claim} for claim in ("never logs", "never waits")]
    judge(cli, judged(cli, PROVEN, *unproven, people))


KEPT = [{"claim": claim, "note": "No test logs in."} for claim in ("never logs", "never waits")]


def kept(cli) -> list | None:
    code, reply = cli("record", "show", "auth", "--links")
    assert code == 0, reply
    return reply["links"]["D001"].get("unproven")


def test_a_unit_judged_unproven_waits_no_more_and_its_unproven_claims_can_be_read(linked, cli):
    assert (show(cli)["unproven"], kept(cli)) == ({}, None)
    found_unproven(cli)
    listed = show(cli)
    assert (listed["waiting"], listed["unproven"]) == ({}, {"auth": ["D001"]})
    assert show(cli, "auth")["units"] == []
    assert kept(cli) == KEPT


def test_every_unit_of_a_record_is_named_and_shown_when_several_wait_or_were_judged_unproven(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    both = ["D001", "D002"]
    assert show(cli)["waiting"] == {"auth": both}
    assert [unit["unit"] for unit in show(cli, "auth")["units"]] == ["auth:D001", "auth:D002"]
    partial = UNPROVEN | {"proofs": PROVEN["proofs"]}
    judge(cli, *(judged(cli, partial, unit=unit) for unit in both))
    listed = show(cli)
    assert (listed["waiting"], listed["unproven"]) == ({}, {"auth": both})


def test_a_record_named_is_shown_with_the_units_that_wait_in_it_and_no_other(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    for title in ("Bill them", "Pay them"):
        assert cli("unit", "create", "billing", "--kind", "D", stdin=UNIT | {"title": title})[0] == 0
    assert cli("unit", "link", "billing", "--unit", "D002", stdin=LINK)[0] == 0
    assert [unit["unit"] for unit in show(cli, "auth")["units"]] == ["auth:D001"]
    assert [unit["unit"] for unit in show(cli, "billing")["units"]] == ["billing:D002"]


def test_the_same_finding_again_writes_nothing_though_the_code_moved(linked, cli):
    # Else its baseline moves though nothing new was found.
    found_unproven(cli)
    commit(linked, "verify")
    before = links_file(linked, "D001").read_bytes()
    git(linked, "mv", "src/login.py", "src/signin.py")
    found_unproven(cli)
    assert links_file(linked, "D001").read_bytes() == before


def test_another_finding_with_the_same_verdict_takes_the_place_of_the_first(linked, cli):
    found_unproven(cli)
    [unit] = judge(cli, judged(cli, PROVEN, UNPROVEN | {"claim": "never sleeps"}))["units"]
    assert (unit["verdict"], unit["written"]) == ("unproven", True)
    assert kept(cli) == [{"claim": "never sleeps", "note": "No test logs in."}]


def test_a_unit_judged_unproven_can_still_be_named_and_is_shown_without_what_was_found(linked, cli):
    [before] = show(cli, "auth", "--unit", "D001")["units"]
    found_unproven(cli)
    assert show(cli, "auth", "--unit", "D001")["units"] == [before]


def test_an_unproven_unit_whose_code_only_shifted_does_not_wait(linked, cli):
    found_unproven(cli)
    commit(linked, "verify")
    (linked / "src" / "login.py").write_text("# new\n" + (linked / "src" / "login.py").read_text())
    assert show(cli)["waiting"] == {}


@pytest.mark.parametrize("change", ["code", "test", "wording", "a cited unit"])
def test_an_unproven_unit_waits_again_once_it_is_linked_after_a_change(linked, cli, change):
    fields = UNIT | {"statement": "As [[D002]]."}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=fields)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    found_unproven(cli)
    commit(linked, "verify")
    if change == "code":
        edit(linked, "src/login.py", "return check(user)", "return check(user) or None")
    elif change == "test":
        edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    else:
        number, new = ("D001", fields) if change == "wording" else ("D002", UNIT)
        assert cli("unit", "revise", "auth", "--unit", number, stdin=new | {"title": "Reworded"})[0] == 0
    # Stale: it is sync's to link again before a verifier judges it.
    stale = show(cli)
    assert (stale["waiting"], stale["unproven"]) == ({}, {})
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    again = show(cli)
    assert (again["waiting"], again["unproven"], kept(cli)) == ({"auth": ["D001"]}, {}, None)


@pytest.mark.parametrize("folder", [".", "app"])
def test_what_was_found_unproven_is_kept_when_the_code_only_moved(linked, cli, folder):
    found_unproven(cli)
    commit(linked, "verify")
    link_where_it_moved(linked, cli, folder)
    assert (show(cli)["waiting"], kept(cli)) == ({}, KEPT)


def link_where_it_moved(repo: Path, cli, folder: str) -> None:
    # The code and the test of auth:D001 move down in their files, or into those of the folder, and the unit is linked
    # there.
    link = {}
    for kind, was, start, end in (("anchors", "src/login.py", 4, 5), ("proofs", "tests/test_login.py", 1, 2)):
        now = (Path(folder) / was).as_posix()
        text = (repo / was).read_text()
        (repo / now).parent.mkdir(parents=True, exist_ok=True)
        git(repo, "mv", "-k", was, now)
        (repo / now).write_text("# new\n" + text)
        link[kind] = [{"file": now, "start": start + 1, "end": end + 1}]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0


def test_sending_the_same_link_again_keeps_what_was_found_unproven(linked, cli):
    found_unproven(cli)
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert (show(cli)["waiting"], kept(cli)) == ({}, KEPT)


@pytest.mark.parametrize(("proofs", "left"), [(LINK["proofs"], KEPT), ([], None)])
def test_sync_keeps_what_was_found_unproven_only_for_the_same_link(linked, cli, proofs, left):
    found_unproven(cli)
    claim = {"claim": "login checks", "mark": "holds", "anchors": LINK["anchors"], "proofs": proofs}
    sent = {"unit": "auth:D001", "confidence": "high", "reason": "Read.", "claims": [claim]}
    code, reply = cli("sync", "judge", "--approved", "auth:D001", stdin={"units": [sent]})
    assert (code, reply["units"][0]["action"]) == (0, "linked")
    assert kept(cli) == left


@pytest.mark.parametrize(
    ("claim", "waits"),
    [
        (PROVEN, {}),
        # The test is left unused, so the link is wrong.
        (UNPROVEN, {"auth": ["D001"]}),
        ({"claim": "x", "mark": "broken", "anchors": ["A1"], "note": "It returns."}, {"auth": ["D001"]}),
    ],
)
def test_what_was_found_unproven_is_dropped_once_the_unit_is_judged_otherwise(linked, cli, claim, waits):
    found_unproven(cli)
    [unit] = judge(cli, judged(cli, claim))["units"]
    listed = show(cli)
    assert (unit["written"], listed["waiting"], listed["unproven"], kept(cli)) == (True, waits, {}, None)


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


def test_a_claim_whose_test_is_not_linked_makes_the_link_wrong_and_keeps_nothing_as_unproven(linked, cli):
    found_unproven(cli)
    reply = judge(cli, judged(cli, PROVEN, UNLINKED, UNPROVEN | {"claim": "never waits"}))
    [unit] = reply["units"]
    assert (unit["verdict"], unit["idle"], unit["state"]) == ("wrong_link", [], "implemented")
    assert [(claim["claim"], claim["mark"]) for claim in unit["open"]] == [
        ("never logs", "unlinked"),
        ("never waits", "unproven"),
    ]
    assert reply["to_fix"] == ["auth:D001"]
    assert "never logs: test_quiet in test_login.py does." in reply["table"]
    listed = show(cli)
    assert (listed["waiting"], listed["unproven"], kept(cli)) == ({"auth": ["D001"]}, {}, None)


def test_a_proof_that_catches_part_of_a_claim_whose_other_test_is_not_linked_serves_it(linked, cli):
    [unit] = judge(cli, judged(cli, UNLINKED | {"proofs": PROVEN["proofs"]}))["units"]
    assert (unit["verdict"], unit["idle"]) == ("wrong_link", [])


def test_one_broken_claim_makes_a_unit_broken_though_another_is_proven(linked, cli):
    broken = {"claim": "never logs", "mark": "broken", "anchors": ["A1"], "note": "It logs."}
    assert judge(cli, judged(cli, PROVEN, broken))["units"][0]["verdict"] == "broken"
    assert state(linked) == "implemented"


def test_a_place_any_claim_uses_is_not_idle(linked, cli):
    login = {"file": "src/login.py", "start": 4, "end": 5}
    link = {
        "anchors": [login, {"file": "src/login.py", "start": 8, "end": 9}],
        "proofs": [LINK["proofs"][0], {"file": "tests/test_login.py", "start": 2, "end": 2}],
    }
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    [unit] = judge(cli, judged(cli, PROVEN, PROVEN | {"claim": "check passes", "anchors": ["A2"]}))["units"]
    assert (unit["verdict"], unit["idle"]) == ("wrong_link", ["P2"])
    both = UNPROVEN | {
        "claim": "check passes",
        "anchors": ["A2"],
        "proofs": [{"proof": p, "breaks": "x"} for p in ("P1", "P2")],
    }
    [unit] = judge(cli, judged(cli, PROVEN, both))["units"]
    assert (unit["verdict"], unit["idle"]) == ("unproven", [])


def test_a_claim_no_code_could_carry_does_not_hold_a_unit_back(linked, cli):
    [unit] = judge(cli, judged(cli, PROVEN, {"claim": "who may ask", "mark": "not_code", "note": "People."}))["units"]
    assert (unit["verdict"], unit["open"]) == ("verified", [])


ABSENT = {"claim": "no command signs up", "mark": "needs_no_test", "note": "Searched the commands: none."}
TOLD = {"claim": "the agent asks first", "mark": "needs_no_test", "anchors": ["A1"], "note": "Read A1."}


@pytest.mark.parametrize("claim", [ABSENT, TOLD])
def test_a_claim_that_needs_no_test_does_not_hold_a_unit_back(linked, cli, claim):
    [unit] = judge(cli, judged(cli, PROVEN, claim))["units"]
    assert (unit["verdict"], unit["open"], unit["idle"]) == ("verified", [], [])
    [unit] = judge(cli, judged(cli, UNPROVEN | {"proofs": PROVEN["proofs"]}, claim))["units"]
    assert (unit["verdict"], [one["claim"] for one in unit["open"]]) == ("unproven", ["login checks"])


def test_a_claim_that_needs_no_test_can_name_a_proof(linked, cli):
    [unit] = judge(cli, judged(cli, TOLD | {"proofs": PROVEN["proofs"]}))["units"]
    assert (unit["verdict"], unit["idle"]) == ("verified", [])


def test_a_unit_whose_claims_all_need_no_test_is_verified_with_no_proof(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": LINK["anchors"]})[0] == 0
    [unit] = judge(cli, judged(cli, TOLD))["units"]
    assert (unit["verdict"], unit["written"], state(linked)) == ("verified", True, "verified")
    assert show(cli) | {"next": []} == {"status": "ok", "waiting": {}, "unproven": {}, "next": []}


def test_a_claim_that_needs_no_test_says_what_was_read_or_searched(linked, cli):
    reply = refused(cli, judged(cli, PROVEN, {"claim": "no command signs up", "mark": "needs_no_test"}))
    assert "a claim that is needs_no_test needs a note" in reply["message"]


def test_a_claim_that_no_code_could_carry_is_told_to_need_a_note_and_is_refused_without(linked, cli):
    assert "The note says" in cli("verify", "schema")[1]["marks"]["not_code"]
    reply = refused(cli, judged(cli, PROVEN, {"claim": "who may ask", "mark": "not_code"}))
    assert "a claim that is not_code needs a note" in reply["message"]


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
    assert state(linked) == "verified"
    assert cli("links", "check")[1]["stale"] == []


def test_a_verified_unit_goes_stale_and_is_implemented_once_linked_again(linked, cli):
    judge(cli, judged(cli))
    commit(linked, "verify")
    edit(linked, "src/login.py", "return check(user)", "return check(user) or None")
    assert [unit["state"] for unit in cli("links", "check")[1]["stale"]] == ["verified"]
    link = {"anchors": [{"file": "src/login.py", "start": 4, "end": 5}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    assert state(linked) == "implemented"


def test_sending_the_same_link_again_keeps_a_unit_verified_whatever_its_places_are_named(linked, cli):
    judge(cli, judged(cli))
    renamed = LINK | {"anchors": [LINK["anchors"][0] | {"name": "another name"}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=renamed)[0] == 0
    assert state(linked) == "verified"


@pytest.mark.parametrize("folder", [".", "app"])
def test_a_verified_unit_stays_so_when_its_code_only_moved(linked, cli, folder):
    judge(cli, judged(cli))
    commit(linked, "verify")
    link_where_it_moved(linked, cli, folder)
    assert state(linked) == "verified"


@pytest.mark.parametrize("kind", ["anchors", "proofs"])
def test_a_verified_unit_stays_so_in_whatever_order_its_places_are_sent(linked, cli, kind):
    other = {
        "anchors": {"file": "src/login.py", "start": 8, "end": 9},
        "proofs": {"file": "tests/test_login.py", "start": 2, "end": 2},
    }[kind]
    places = [*LINK[kind], other]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {kind: places})[0] == 0
    seen = {"anchors": ["A1", "A2"], "proofs": [{"proof": proof, "breaks": "return None"} for proof in ("P1", "P2")]}
    judge(cli, judged(cli, PROVEN | {kind: seen[kind]}))
    assert state(linked) == "verified"
    # One of the two orders is not the one the links file holds.
    for sent in (places, places[::-1]):
        assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {kind: sent})[0] == 0
        assert state(linked) == "verified"


def test_a_verified_unit_that_loses_one_of_two_places_with_the_same_text_is_implemented_again(linked, cli):
    (linked / "src" / "copy.py").write_text((linked / "src" / "login.py").read_text())
    git(linked, "add", "-A")
    twice = LINK | {"anchors": [*LINK["anchors"], LINK["anchors"][0] | {"file": "src/copy.py"}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=twice)[0] == 0
    judge(cli, judged(cli, PROVEN | {"anchors": ["A1", "A2"]}))
    assert state(linked) == "verified"
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert state(linked) == "implemented"


@pytest.mark.parametrize(
    "link",
    [
        LINK | {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}]},
        LINK | {"proofs": [{"file": "tests/test_login.py", "start": 2, "end": 2}]},
        LINK | {"anchors": LINK["proofs"], "proofs": LINK["anchors"]},
    ],
)
def test_a_verified_unit_linked_to_anything_else_is_implemented_again(linked, cli, link):
    judge(cli, judged(cli))
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    assert state(linked) == "implemented"


@pytest.mark.parametrize("reworded", ["D001", "D002"])
def test_a_verified_unit_linked_again_after_a_rewording_is_implemented_again(linked, cli, reworded):
    # D001 cites D002, so a rewording of either is another claim.
    fields = {"D001": UNIT | {"statement": "As [[D002]]."}, "D002": UNIT | {"title": "Two"}}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=fields["D001"])[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    judge(cli, judged(cli))
    changed = fields[reworded] | {"title": "Reworded"}
    assert cli("unit", "revise", "auth", "--unit", reworded, stdin=changed)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert state(linked) == "implemented"


def test_a_judgement_of_what_stood_there_before_is_refused(linked, cli):
    sent = judged(cli)
    edit(linked, "src/login.py", "    return True", "    return False")
    link = {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=link)[0] == 0
    reply = refused(cli, sent)
    assert reply["error"] == "not_allowed_now"
    assert "auth:D001 is not as `verify show` gave it" in reply["message"]


@pytest.mark.parametrize("change", ["an anchor", "a proof", "a cited unit", "the unit"])
def test_what_was_seen_changes_with_all_that_was_shown(linked, cli, change):
    cites = UNIT | {"title": "Two", "statement": "As [[D001]]."}
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=cites)[0] == 0
    link = {"anchors": [{"file": "src/login.py", "start": 8, "end": 9}], "proofs": [LINK["proofs"][0]]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    sent = judged(cli, unit="D002")
    if change == "a proof":
        edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    elif change == "an anchor":
        edit(linked, "src/login.py", "return True", "return False")
    elif change == "a cited unit":
        assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"title": "Reworded"})[0] == 0
    else:
        assert cli("unit", "revise", "auth", "--unit", "D002", stdin=cites | {"title": "Three"})[0] == 0
    assert "auth:D002 is stale" in refused(cli, sent)["message"]
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=link)[0] == 0
    assert "auth:D002 is not as `verify show` gave it" in refused(cli, sent)["message"]


@pytest.mark.parametrize("reworded", ["D002", "D003"])
def test_what_was_seen_changes_with_each_unit_cited(linked, cli, reworded):
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Three"})[0] == 0
    cites = UNIT | {"statement": "As [[D002]] and [[D003]]."}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=cites)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    sent = judged(cli)
    assert cli("unit", "revise", "auth", "--unit", reworded, stdin=UNIT | {"title": "Reworded"})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert "auth:D001 is not as `verify show` gave it" in refused(cli, sent)["message"]


def test_a_judgement_still_holds_when_the_code_only_shifted_since_it_was_shown(linked, cli):
    sent = judged(cli)
    (linked / "src" / "login.py").write_text("# new\n" + (linked / "src" / "login.py").read_text())
    assert judge(cli, sent)["units"][0]["state"] == "verified"


def test_the_ids_follow_the_order_of_the_places_and_a_judgement_of_another_order_is_refused(linked, cli):
    login, check = {"file": "src/login.py", "start": 4, "end": 5}, {"file": "src/login.py", "start": 8, "end": 9}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": [check, login]})[0] == 0
    [unit] = show(cli, "auth")["units"]
    assert [place["at"] for place in unit["anchors"].values()] == ["src/login.py:4-5", "src/login.py:8-9"]
    sent = judged(cli, UNPROVEN | {"anchors": ["A1", "A2"]})
    one, two = "def login(user):\n    return check(user)\n", "def check(user):\n    return True\n"
    (linked / "src" / "login.py").write_text(f"import os\n\n\n{two}\n\n{one}")
    assert "is not as `verify show` gave it" in refused(cli, sent)["message"]


def test_a_unit_whose_link_is_wrong_keeps_its_links_file_as_it_was(linked, cli):
    # Else its baseline moves though nothing was confirmed.
    before = links_file(linked, "D001").read_bytes()
    git(linked, "mv", "src/login.py", "src/signin.py")
    judge(cli, judged(cli, UNPROVEN))
    assert links_file(linked, "D001").read_bytes() == before


@pytest.mark.parametrize("kind", ["anchors", "proofs"])
def test_places_that_end_up_at_the_same_lines_are_one(linked, cli, kind):
    lines = "one\ntwo\nthree\n"
    for name in ("a", "b"):
        (linked / "src" / f"{name}.py").write_text(lines)
    git(linked, "add", "-A")
    places = [{"file": f"src/{name}.py", "start": 1, "end": 3} for name in ("a", "b")]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {kind: places})[0] == 0
    commit(linked, "link")
    for name in ("a", "b"):
        (linked / "src" / f"{name}.py").unlink()
    # Much else beside them, so git takes the file for a new one and not for either of the two renamed.
    (linked / "src" / "d.py").write_text("# new\n" + lines + "".join(f"other {n}\n" for n in range(40)))
    git(linked, "add", "-A")
    [unit] = show(cli, "auth")["units"]
    assert [place["at"] for place in unit[kind].values()] == ["src/d.py:2-4"]
    assert judge(cli, judged(cli))["units"][0]["written"] is True
    assert [place["file"] for place in json.loads(links_file(linked, "D001").read_text())[kind]] == ["src/d.py"]


def test_places_that_start_at_one_line_and_end_at_others_stay_apart(linked, cli):
    places = [{"file": "src/login.py", "start": 4, "end": end} for end in (5, 9)]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": places})[0] == 0
    [unit] = show(cli, "auth")["units"]
    assert {place["at"] for place in unit["anchors"].values()} == {"src/login.py:4-5", "src/login.py:4-9"}


def test_a_rejected_approach_is_neither_shown_nor_judged(linked, cli):
    code, reply = cli("verify", "show", "auth", "--unit", "R001")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "auth:R001 is not linked" in reply["message"]


@pytest.mark.parametrize(
    ("wrong", "told"),
    [
        ({"anchors": ["A7"]}, "auth:D001 has no A7"),
        ({"proofs": [{"proof": "P9", "breaks": "return None in login"}]}, "auth:D001 has no P9"),
        ({"proofs": [{"proof": "A1", "breaks": "return None in login"}]}, "proof"),
    ],
)
def test_a_judgement_with_wrong_ids_alone_is_invalid(linked, cli, wrong, told):
    reply = refused(cli, judged(cli, PROVEN | wrong))
    assert reply["error"] == "invalid_input"
    assert told in reply["message"]


def test_the_tenth_place_is_named_by_its_id_like_the_others(linked, cli):
    (linked / "tests" / "test_ten.py").write_text(
        "".join(f"def test_{n}():\n    assert login({n})\n" for n in range(10))
    )
    git(linked, "add", "-A")
    proofs = [{"file": "tests/test_ten.py", "start": 2 * n + 1, "end": 2 * n + 2} for n in range(10)]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"proofs": proofs})[0] == 0
    used = [{"proof": f"P{n}", "breaks": "return None in login"} for n in range(1, 11)]
    [unit] = judge(cli, judged(cli, PROVEN | {"proofs": used}))["units"]
    assert (unit["verdict"], unit["idle"]) == ("verified", [])


def test_the_units_to_fix_are_named_with_the_most_serious_first(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    broken = {"claim": "x", "mark": "broken", "note": "It returns."}
    reply = judge(cli, judged(cli, {"claim": "x", "mark": "unproven", "note": "n"}), judged(cli, broken, unit="D002"))
    assert reply["to_fix"] == ["auth:D002", "auth:D001"]


def test_judging_waits_for_the_lock_of_the_record(linked, cli, monkeypatch):
    seen = []
    real = linking.write

    def write(folder: Path, number: str, new: LinksFile) -> bool:
        seen.append(lock_is_held(folder))
        return real(folder, number, new)

    monkeypatch.setattr(linking, "write", write)
    judge(cli, judged(cli))
    assert seen == [True]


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


def test_the_faults_of_the_units_after_one_that_is_refused_are_told_too(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    planned = {"unit": "auth:D009", "seen": "x", "claims": [PROVEN]}
    # Of a unit that changed, no other fault is told: its places are not those that were judged (verify-judge:D009).
    changed = judged(cli, PROVEN | {"anchors": ["A9"]}, unit="D002") | {"seen": "x"}
    reply = refused(cli, planned, changed, judged(cli, PROVEN | {"anchors": ["A7"]}))
    assert "auth:D009 is not linked" in reply["message"]
    assert "auth:D002 is not as `verify show` gave it" in reply["message"]
    assert "auth:D001 has no A7" in reply["message"]
    assert "A9" not in reply["message"]


def test_every_wrong_id_of_every_unit_is_told_at_once(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    first, second = PROVEN | {"anchors": ["A7", "A8"]}, PROVEN | {"anchors": ["A9"]}
    reply = refused(cli, judged(cli, first), judged(cli, second, unit="D002"))
    assert all(told in reply["message"] for told in ("D001 has no A7", "D001 has no A8", "D002 has no A9"))


def test_a_judgement_sent_again_still_holds_once_it_was_recorded(linked, cli):
    sent = judged(cli)
    for _ in range(2):
        assert judge(cli, sent)["units"][0]["verdict"] == "verified"


def test_the_table_has_a_row_for_each_unit_with_what_is_missing(linked, cli):
    table = judge(cli, judged(cli, UNPROVEN | {"note": "a | b"}))["table"].splitlines()
    assert table[2:] == ["| auth:D001 | wrong link | no claim uses P1; login checks: a \\| b |"]


@pytest.mark.parametrize("args", [(), ("auth",), ("auth", "--unit", "D001")])
def test_nothing_is_shown_while_any_file_of_the_tree_is_damaged(linked, cli, args):
    unit_file(linked, "R001").write_text("not json")
    refused_as_damaged(cli("verify", "show", *args), "blueprint/auth/R001.json")


def test_nothing_is_recorded_while_any_file_of_the_tree_is_damaged(linked, cli):
    sent = judged(cli)
    unit_file(linked, "R001").write_text("not json")
    refused_as_damaged(cli("verify", "judge", stdin={"units": [sent]}), "blueprint/auth/R001.json")
    assert state(linked) == "implemented"


@pytest.mark.parametrize("words", [("verify", "schema", "x"), ("verify", "judge", "x"), ("verify", "show", "a", "b")])
def test_an_extra_argument_is_refused(linked, cli, words):
    assert cli(*words)[1]["error"] == "invalid_input"


def test_units_of_two_records_judged_at_once_are_each_recorded_in_their_own_and_told_in_the_table(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    assert cli("unit", "create", "billing", "--kind", "D", stdin=UNIT)[0] == 0
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    [seen] = show(cli, "billing")["units"]
    partial = UNPROVEN | {"proofs": PROVEN["proofs"]}
    reply = judge(cli, judged(cli), {"unit": "billing:D001", "seen": seen["seen"], "claims": [partial]})
    assert [row.split(" | ")[:2] for row in reply["table"].splitlines()[2:]] == [
        ["| auth:D001", "verified"],
        ["| billing:D001", "unproven"],
    ]
    assert state(linked) == "verified"
    assert show(cli)["unproven"] == {"billing": ["D001"]}


def test_a_write_that_fails_names_every_unit_recorded_before_it_and_no_other(linked, cli, monkeypatch):
    real = linking.write

    def fails_on_d003(folder: Path, number: str, new: LinksFile) -> bool:
        if number == "D003":
            raise PermissionError(13, "Permission denied")
        return real(folder, number, new)

    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Lock it"})[0] == 0
    for unit in ("D002", "D003"):
        assert cli("unit", "link", "auth", "--unit", unit, stdin=LINK)[0] == 0
    sent = [judged(cli, unit=unit) for unit in ("D001", "D002", "D003")]
    monkeypatch.setattr(linking, "write", fails_on_d003)
    assert refused(cli, *sent)["message"].endswith("Written before it: auth:D001, auth:D002.")


def test_a_write_that_fails_names_the_units_recorded_before_it(linked, cli, monkeypatch):
    real = linking.write

    def fails_on_d002(folder: Path, number: str, new: LinksFile) -> bool:
        if number == "D002":
            raise PermissionError(13, "Permission denied")
        return real(folder, number, new)

    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    sent = [judged(cli), judged(cli, unit="D002")]
    monkeypatch.setattr(linking, "write", fails_on_d002)
    reply = refused(cli, *sent)
    assert reply["error"] == "environment"
    assert "Written before it: auth:D001" in reply["message"]
    assert (state(linked), state(linked, "D002")) == ("verified", "implemented")
