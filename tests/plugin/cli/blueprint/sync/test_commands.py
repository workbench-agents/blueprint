import json
from pathlib import Path

import pytest

from blueprint.links.model import LinksFile
from blueprint.links import linking
from tests.plugin.cli.blueprint.links.support import commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import AUTH, UNIT, edit_record, links_file, refused_as_damaged, unit_file

ANCHOR = {"file": "src/login.py", "start": 4, "end": 5}
PROOF = {"file": "tests/test_login.py", "start": 1, "end": 2}


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth with D001 linked, D002 planned and R001; all committed.
    return linked_repo(repo, cli)


def judged(unit: str = "auth:D002", *claims: dict, **fields: object) -> dict:
    claims = claims or ({"claim": "login checks", "mark": "holds", "anchors": [ANCHOR], "proofs": [PROOF]},)
    return {"unit": unit, "confidence": "high", "reason": "Read.", "claims": list(claims)} | fields


def judge(cli, *units: dict, approved: tuple[str, ...] = (), own_change: tuple[str, ...] = ()) -> dict:
    flags = [word for name in approved for word in ("--approved", name)]
    flags += [word for name in own_change for word in ("--own-change", name)]
    code, reply = cli("sync", "judge", *flags, stdin={"units": list(units)})
    assert code == 0, reply
    return reply


def state(repo: Path, unit: str) -> str:
    path = links_file(repo, unit)
    return json.loads(path.read_text())["state"] if path.exists() else "planned"


def test_schema_returns_the_form_and_what_each_word_means(cli):
    code, reply = cli("sync", "schema")
    assert code == 0
    assert "units" in reply["schema"]["properties"]
    claim = reply["schema"]["$defs"]["Claim"]["properties"]["claim"]
    assert claim["maxLength"] == 160
    assert set(reply["marks"]) == {"holds", "differs", "not_built", "not_code"}
    assert list(reply["verdicts"]) == ["conflict", "revise", "not_built", "in_step", "not_code"]
    assert set(reply["confidence"]) == {"high", "medium", "low"}
    assert set(reply["actions"]) == {"linked", "let_through", "ask", "raise"}
    assert set(reply["high_impact"]) == {
        "constraint", "cited", "owns", "anchor_lost", "proof_lost", "proof_changed",
    }  # fmt: skip


def test_the_schema_says_of_each_word_its_own_meaning_and_that_one_unit_at_least_is_sent(cli):
    _, reply = cli("sync", "schema")
    meanings = {
        "marks": {
            "holds": "does what the claim says",
            "differs": "would do the wrong thing",
            "not_built": "No code carries the claim out yet",
            "not_code": "No code could",
        },
        "confidence": {
            "high": "read for every claim",
            "medium": "rests on inference",
            "low": "could not be told",
        },
        "verdicts": {
            "conflict": "nothing shows that it was meant",
            "revise": "and it was meant",
            "not_built": "has no code yet",
            "in_step": "Every claim holds",
            "not_code": "No claim is one that code could carry out",
        },
        "actions": {
            "linked": "is linked to the places sent",
            "let_through": "small decision the session changed itself",
            "ask": "ask the user",
            "raise": "the user decides what changes",
        },
        "high_impact": {
            "constraint": "is a constraint",
            "cited": "cite it",
            "owns": "belong to it",
            "anchor_lost": "file of an anchor is gone",
            "proof_lost": "file of a proof is gone",
            "proof_changed": "was edited",
        },
    }
    for words, meant in meanings.items():
        assert {word for word, about in reply[words].items() if meant[word] in about} == set(meant)
    assert reply["schema"]["properties"]["units"]["minItems"] == 1


def test_a_planned_unit_in_step_is_linked_and_its_places_named_after_their_claims(linked, cli):
    [unit] = judge(cli, judged())["units"]
    assert (unit["verdict"], unit["action"], unit["impact"], unit["written"]) == ("in_step", "linked", None, True)
    kept = json.loads(links_file(linked, "D002").read_text())
    assert kept["state"] == "implemented"
    assert [place["name"] for place in kept["anchors"] + kept["proofs"]] == ["login checks", "login checks"]
    assert judge(cli, judged())["units"][0]["written"] is False


def test_the_judgement_can_be_in_a_file(linked, cli, tmp_path):
    file = tmp_path / "judgement.json"
    file.write_text(json.dumps({"units": [judged()]}))
    code, reply = cli("sync", "judge", "--from", str(file))
    assert (code, reply["units"][0]["written"]) == (0, True)


def test_each_claim_with_no_proof_or_no_anchor_is_named(linked, cli):
    absent = {"claim": "nothing is logged", "mark": "holds"}
    bare = {"claim": "login checks", "mark": "holds", "anchors": [ANCHOR]}
    [unit] = judge(cli, judged("auth:D002", absent, bare))["units"]
    assert unit["not_proven"] == ["nothing is logged", "login checks"]
    assert unit["not_anchored"] == ["nothing is logged"]
    assert unit["action"] == "linked"


@pytest.mark.parametrize(
    ("claim", "verdict"),
    [
        ({"claim": "x", "mark": "differs"}, "conflict"),
        ({"claim": "x", "mark": "not_built"}, "not_built"),
        ({"claim": "x", "mark": "not_code"}, "not_code"),
    ],
)
def test_a_unit_not_in_step_is_not_linked(linked, cli, claim, verdict):
    [unit] = judge(cli, judged("auth:D002", claim))["units"]
    assert (unit["verdict"], unit["action"], unit["written"]) == (verdict, "raise", False)
    assert state(linked, "D002") == "planned"


def test_a_unit_to_revise_keeps_its_proposal_and_what_showed_it_was_meant(linked, cli):
    claim = {"claim": "x", "mark": "differs", "meant": "the contract changed"}
    [unit] = judge(cli, judged("auth:D002", claim, proposal={"statement": "New."}))["units"]
    assert unit["verdict"] == "revise"
    assert unit["proposal"] == {"statement": "New."}
    assert unit["unmet"] == [{"claim": "x", "mark": "differs", "meant": "the contract changed"}]
    [unit] = judge(cli, judged("auth:D002", {"claim": "x", "mark": "not_built"}))["units"]
    assert unit["unmet"] == [{"claim": "x", "mark": "not_built"}]


def test_a_linked_unit_not_in_step_is_told_which_claims_are_unmet_and_only_those_that_hold_as_not_proven(linked, cli):
    proven = {"claim": "login checks", "mark": "holds", "anchors": [ANCHOR], "proofs": [PROOF]}
    unmet = {"claim": "it logs", "mark": "differs"}
    text = {"claim": "people like it", "mark": "not_code"}
    [unit] = judge(cli, judged("auth:D001", proven, unmet, text))["units"]
    assert (unit["not_proven"], unit["not_anchored"], unit["unmet"]) == ([], [], [unmet])
    assert not {"gained", "lost"} & set(unit)


def test_the_proposal_of_a_unit_in_conflict_is_returned_whole(linked, cli):
    proposal = {"title": "New", "statement": "New.", "why": "It changed."}
    [unit] = judge(cli, judged("auth:D002", {"claim": "x", "mark": "differs"}, proposal=proposal))["units"]
    assert (unit["verdict"], unit["proposal"]) == ("conflict", proposal)


def test_a_low_confidence_leaves_a_planned_unit_to_the_user(linked, cli):
    [unit] = judge(cli, judged(confidence="low"))["units"]
    assert unit["action"] == "ask"
    assert state(linked, "D002") == "planned"
    [unit] = judge(cli, judged(confidence="medium"))["units"]
    assert unit["action"] == "linked"


def make_stale(repo: Path) -> None:
    edit(repo, "src/login.py", "return check(user)", "return check(user) or False")
    commit(repo, "change login")


@pytest.mark.parametrize(("confidence", "action"), [("high", "linked"), ("medium", "ask"), ("low", "ask")])
def test_a_stale_unit_of_low_impact_is_linked_only_when_the_agent_is_sure(linked, cli, confidence, action):
    make_stale(linked)
    [unit] = judge(cli, judged("auth:D001", confidence=confidence))["units"]
    assert unit["impact"] == {"level": "low", "because": []}
    assert unit["action"] == action
    assert bool(cli("links", "check")[1]["stale"]) is (action == "ask")


def test_a_stale_unit_of_high_impact_waits_for_the_user_and_is_linked_once_approved(linked, cli):
    make_stale(linked)
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"title": "Two", "why": "As [[D001]]."})[0] == 0
    assert cli("unit", "create", "auth", "--kind", "R", stdin=UNIT | {"title": "Three", "of": "D001"})[0] == 0
    [unit] = judge(cli, judged("auth:D001"))["units"]
    assert unit["impact"] == {"level": "high", "because": ["cited", "owns"]}
    assert (unit["action"], unit["written"]) == ("ask", False)
    assert cli("links", "check")[1]["stale"][0]["impact"] == unit["impact"]
    [unit] = judge(cli, judged("auth:D001"), approved=("auth:D001",))["units"]
    assert (unit["action"], unit["written"]) == ("linked", True)
    assert cli("links", "check")[1]["stale"] == []


def change_test(repo: Path) -> None:
    edit(repo, "tests/test_login.py", "login('ann')", "login('bob')")
    commit(repo, "change the test")


def reworded(repo: Path, cli, unit: str = "D001") -> None:
    # The session changed the decision, its code and its test.
    sent = UNIT | {"statement": "Changed by the session."}
    assert cli("unit", "revise", "auth", "--unit", unit, stdin=sent)[0] == 0
    make_stale(repo)
    change_test(repo)


OWN = ("auth:D001",)


def test_a_small_change_of_the_sessions_own_is_linked_without_asking_and_told_apart(linked, cli):
    reworded(linked, cli)
    [unit] = judge(cli, judged("auth:D001"))["units"]
    assert (unit["action"], unit["impact"]["because"]) == ("ask", ["proof_changed"])
    reply = judge(cli, judged("auth:D001"), judged("auth:D002"), own_change=OWN)
    assert [(unit["action"], unit["written"]) for unit in reply["units"]] == [("let_through", True), ("linked", True)]
    assert reply["to_decide"] == []
    rows = reply["table"].splitlines()[2:]
    assert [row.split(" | ")[-1].strip(" |") for row in rows] == [
        "linked, a small change of the session's own",
        "linked",
    ]
    assert cli("links", "check")[1]["stale"] == []
    [again] = judge(cli, judged("auth:D001"), own_change=OWN)["units"]
    assert (again["action"], again["written"]) == ("let_through", False)


@pytest.mark.parametrize("confidence", ["medium", "low"])
def test_a_change_of_the_sessions_own_waits_for_the_user_when_the_agent_is_not_sure(linked, cli, confidence):
    reworded(linked, cli)
    reply = judge(cli, judged("auth:D001", confidence=confidence), own_change=OWN)
    assert (reply["units"][0]["action"], reply["to_decide"]) == ("ask", ["auth:D001"])


def test_a_change_of_the_sessions_own_of_low_impact_is_told_apart_too(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"statement": "Changed."})[0] == 0
    [unit] = judge(cli, judged("auth:D001"), own_change=OWN)["units"]
    assert (unit["action"], unit["impact"]["because"]) == ("let_through", [])


def own_change_refused(cli, unit: str, why: str, *claims: dict) -> None:
    # The whole call is: the unit sent beside it stays planned.
    before = cli("links", "check")[1]["stale"]
    sent = {"units": [judged(unit, *claims), judged("auth:D002", *claims)]}
    code, reply = cli("sync", "judge", "--own-change", unit, stdin=sent)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert unit in reply["message"]
    assert why in reply["message"]
    assert "--approved" in reply["hint"]
    after = cli("links", "check")[1]
    assert (after["stale"], "auth:D002" in after["planned"]) == (before, True)


def test_an_own_change_is_refused_for_a_unit_others_cite(linked, cli):
    reworded(linked, cli)
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"title": "Two", "why": "As [[D001]]."})[0] == 0
    own_change_refused(cli, "auth:D001", "(cited)")


def test_an_own_change_is_refused_for_a_unit_others_belong_to(linked, cli):
    reworded(linked, cli)
    assert cli("unit", "create", "auth", "--kind", "R", stdin=UNIT | {"title": "Three", "of": "D001"})[0] == 0
    own_change_refused(cli, "auth:D001", "(owns)")


def test_an_own_change_is_refused_for_a_constraint(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"title": "Only here"})[0] == 0
    assert judge(cli, judged("auth:C001"))["units"][0]["action"] == "linked"
    reworded(linked, cli, "C001")
    own_change_refused(cli, "auth:C001", "(constraint)")


def test_an_own_change_is_refused_for_a_unit_that_was_not_reworded(linked, cli):
    make_stale(linked)
    change_test(linked)
    own_change_refused(cli, "auth:D001", "was not reworded since it was linked")


def test_an_own_change_is_refused_for_a_unit_that_only_cites_another(linked, cli):
    make_stale(linked)
    change_test(linked)
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"why": "As [[D002]]."})[0] == 0
    own_change_refused(cli, "auth:D001", "was not reworded since it was linked")


@pytest.mark.parametrize(("file", "why"), [("src/login.py", "(anchor_lost)"), ("tests/test_login.py", "(proof_lost)")])
def test_an_own_change_is_refused_for_a_unit_whose_code_or_test_file_is_gone(linked, cli, file, why):
    reworded(linked, cli)
    git(linked, "rm", "-q", file)
    (linked / "src").mkdir(exist_ok=True)
    (linked / "src" / "new.py").write_text("def enter():\n    return 1\n")
    commit(linked, "drop it")
    claim = {"claim": "x", "mark": "holds", "anchors": [{"file": "src/new.py", "start": 1, "end": 2}]}
    own_change_refused(cli, "auth:D001", why, claim)


def test_an_own_change_is_refused_for_a_unit_never_linked(linked, cli):
    code, reply = cli("sync", "judge", "--own-change", "auth:D002", stdin={"units": [judged("auth:D002")]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth:D002 was never linked" in reply["message"]
    assert state(linked, "D002") == "planned"


def test_every_unit_an_own_change_does_not_fit_is_told_at_once(linked, cli):
    make_stale(linked)
    flags = ("--own-change", "auth:D001", "--own-change", "auth:D002")
    code, reply = cli("sync", "judge", *flags, stdin={"units": [judged("auth:D001"), judged("auth:D002")]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth:D001 was not reworded" in reply["message"]
    assert "auth:D002 was never linked" in reply["message"]
    not_in_step = [judged(unit, {"claim": "x", "mark": "differs"}) for unit in ("auth:D001", "auth:D002")]
    code, reply = cli("sync", "judge", *flags, stdin={"units": not_in_step})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "names auth:D001, auth:D002, which" in reply["message"]


def test_an_own_change_that_leaves_out_a_test_it_had_waits_for_the_user(linked, cli):
    # The test is gone from a file that is still there, which reads as an edited test.
    reworded(linked, cli)
    (linked / "tests" / "test_login.py").write_text("def test_other():\n    assert True\n")
    commit(linked, "drop the test")
    bare = {"claim": "login checks", "mark": "holds", "anchors": [ANCHOR]}
    [unit] = judge(cli, judged("auth:D001", bare), own_change=OWN)["units"]
    assert (unit["action"], unit["impact"]["because"], unit["written"]) == ("ask", ["proof_changed"], False)


TWO_TESTS = "def test_login():\n    assert login('ann')\n\n\ndef test_check():\n    assert check('ann')\n"
SECOND = PROOF | {"start": 5, "end": 6}


def test_an_own_change_with_one_test_fewer_waits_for_the_user_and_with_as_many_does_not(linked, cli):
    (linked / "tests" / "test_login.py").write_text(TWO_TESTS)
    commit(linked, "a second test")
    claim = {"claim": "login checks", "mark": "holds", "anchors": [ANCHOR]}
    both = judged("auth:D001", claim | {"proofs": [PROOF, SECOND]})
    judge(cli, both, approved=OWN)
    commit(linked, "link both")
    reworded(linked, cli)
    [unit] = judge(cli, judged("auth:D001", claim | {"proofs": [PROOF]}), own_change=OWN)["units"]
    assert (unit["action"], unit["written"]) == ("ask", False)
    [unit] = judge(cli, both, own_change=OWN)["units"]
    assert (unit["action"], unit["written"]) == ("let_through", True)


def test_an_own_change_named_after_one_the_user_approved_is_checked_too(linked, cli):
    assert judge(cli, judged("auth:D002"))["units"][0]["action"] == "linked"
    commit(linked, "link D002")
    cites = UNIT | {"title": "Three", "why": "As [[D002]]."}
    assert cli("unit", "create", "auth", "--kind", "R", stdin=cites)[0] == 0
    reworded(linked, cli)
    sent = {"units": [judged("auth:D001"), judged("auth:D002")]}
    flags = ("--approved", "auth:D001", "--own-change", "auth:D001", "--own-change", "auth:D002")
    code, reply = cli("sync", "judge", *flags, stdin=sent)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth:D002 is high" in reply["message"]


def test_only_a_unit_judged_in_step_can_be_an_own_change(linked, cli):
    reworded(linked, cli)
    sent = judged("auth:D001", {"claim": "x", "mark": "differs"})
    code, reply = cli("sync", "judge", "--own-change", "auth:D001", stdin={"units": [judged("auth:D002"), sent]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "--own-change names auth:D001" in reply["message"]
    assert state(linked, "D002") == "planned"


def test_a_unit_the_user_approved_is_linked_on_their_word_though_it_is_an_own_change_too(linked, cli):
    reworded(linked, cli)
    # Refused with --own-change alone.
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"title": "Two", "why": "As [[D001]]."})[0] == 0
    [unit] = judge(cli, judged("auth:D001"), approved=OWN, own_change=OWN)["units"]
    assert (unit["action"], unit["written"]) == ("linked", True)


def test_a_linked_unit_to_be_reworded_waits_for_the_user_however_sure_the_judgement(linked, cli):
    meant = {"claim": "x", "mark": "differs", "meant": "y"}
    reply = judge(cli, judged("auth:D001", meant, proposal={"statement": "New."}))
    [unit] = reply["units"]
    assert (unit["verdict"], unit["action"], unit["written"]) == ("revise", "raise", False)
    assert reply["to_decide"] == ["auth:D001"]


@pytest.mark.parametrize("claim", [{"claim": "x", "mark": "differs"}, None])
def test_only_a_unit_judged_in_step_can_be_approved(linked, cli, claim):
    sent = judged("auth:D002", claim) if claim else judged("auth:D001")
    code, reply = cli("sync", "judge", "--approved", "auth:D002", stdin={"units": [sent]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth:D002" in reply["message"]


def test_a_wrong_approval_links_no_unit_of_the_judgement(linked, cli):
    code, _ = cli("sync", "judge", "--approved", "auth:D001", stdin={"units": [judged("auth:D002")]})
    assert code == 1
    assert state(linked, "D002") == "planned"


def test_an_approval_links_the_unit_it_names_and_no_other_that_waits(linked, cli):
    waiting = [judged(unit, confidence="low") for unit in ("auth:D001", "auth:D002")]
    reply = judge(cli, *waiting, approved=("auth:D002",))
    assert [(unit["action"], unit["written"]) for unit in reply["units"]] == [("ask", False), ("linked", True)]
    assert reply["to_decide"] == ["auth:D001"]


@pytest.mark.parametrize(("confidence", "action"), [("high", "linked"), ("medium", "ask")])
def test_a_linked_unit_that_is_not_stale_is_linked_anew_only_when_the_agent_is_sure(linked, cli, confidence, action):
    # Else a link is replaced on an inference. A unit never linked has none to lose.
    [unit] = judge(cli, judged("auth:D001", confidence=confidence))["units"]
    assert (unit["action"], unit["impact"]) == (action, {"level": "low", "because": []})


def test_a_constraint_waits_for_the_user_only_when_it_is_stale(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"title": "Only here"})[0] == 0
    assert judge(cli, judged("auth:C001"))["units"][0]["action"] == "linked"
    [unit] = judge(cli, judged("auth:C001"))["units"]
    assert (unit["action"], unit["impact"]["because"]) == ("linked", ["constraint"])
    make_stale(linked)
    [unit] = judge(cli, judged("auth:C001"))["units"]
    assert (unit["action"], unit["impact"]["because"]) == ("ask", ["constraint"])


@pytest.fixture
def moved(linked, cli) -> Path:
    # D001 is cited, so its impact is high, and its code moved to another file.
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"title": "Two", "why": "As [[D001]]."})[0] == 0
    commit(linked, "cite D001")
    git(linked, "mv", "src/login.py", "src/signin.py")
    return linked


THERE = {"claim": "login checks", "mark": "holds", "anchors": [ANCHOR | {"file": "src/signin.py"}], "proofs": [PROOF]}
OTHER_LINES = {"file": "src/signin.py", "start": 8, "end": 9}


@pytest.mark.parametrize(
    ("claim", "gained", "lost"),
    [
        (THERE, [], []),
        (THERE | {"anchors": [OTHER_LINES]}, [("anchor", "src/signin.py")], [("anchor", "src/signin.py")]),
        (THERE | {"proofs": []}, [], [("proof", "tests/test_login.py")]),
    ],
)
def test_a_unit_that_is_not_stale_is_linked_whatever_depends_on_it_and_what_its_link_gains_and_loses_is_told(
    moved, cli, claim, gained, lost
):
    [unit] = judge(cli, judged("auth:D001", claim))["units"]
    assert (unit["action"], unit["impact"]["because"]) == ("linked", ["cited"])
    assert [(place["kind"], place["file"]) for place in unit["gained"]] == gained
    assert [(place["kind"], place["file"]) for place in unit["lost"]] == lost


def test_a_unit_that_is_not_stale_waits_for_the_user_when_the_agent_is_not_sure(moved, cli):
    [unit] = judge(cli, judged("auth:D001", THERE, confidence="medium"))["units"]
    assert (unit["action"], unit["written"]) == ("ask", False)
    assert (unit["gained"], unit["lost"]) == ([], [])


def test_edited_lines_are_a_place_gained_and_one_lost(linked, cli):
    make_stale(linked)
    [unit] = judge(cli, judged("auth:D001"))["units"]
    kept = json.loads(git(linked, "show", f"HEAD:{links_file(linked, 'D001').relative_to(linked)}"))["anchors"][0]
    place = {"kind": "anchor", "file": "src/login.py", "lines": 2}
    assert unit["gained"] == [place | {"name": "login checks", "start": 4, "end": 5}]
    assert unit["lost"] == [place | {"name": kept.get("name"), "start": None, "end": None}]


def test_two_places_of_one_name_are_told_apart_by_where_their_lines_are_now(linked, cli):
    def told(*starts: tuple[int, int]) -> dict[str, list[tuple]]:
        anchors = [{"file": "src/login.py", "start": start, "end": end} for start, end in starts]
        claim = {"claim": "x", "mark": "holds", "anchors": anchors, "proofs": [PROOF]}
        [unit] = judge(cli, judged("auth:D001", claim))["units"]
        return {
            side: sorted((one["name"], one["start"], one["end"]) for one in unit[side]) for side in ("gained", "lost")
        }

    told((1, 1))
    assert told((4, 5), (8, 9))["gained"] == [("x", 4, 5), ("x", 8, 9)]
    file = linked / "src/login.py"
    file.write_text("# moved\n" + file.read_text())
    assert told((2, 2))["lost"] == [("x", 5, 6), ("x", 9, 10)]


def test_a_name_that_holds_the_claim_already_is_kept_as_it_is(linked, cli):
    def names(claim: str, name: str) -> list[str]:
        judge(cli, judged("auth:D001", {"claim": claim, "mark": "holds", "anchors": [ANCHOR | {"name": name}]}))
        return [place["name"] for place in json.loads(links_file(linked, "D001").read_text())["anchors"]]

    assert names("login checks", "check") == ["check: login checks"]
    assert names("login checks", "check: login checks; check: it refuses") == ["check: login checks; check: it refuses"]
    assert names("login checks", "login checks; it refuses") == ["login checks; it refuses"]
    assert names("log", "check: login") == ["check: login: log"]


def test_of_two_places_with_the_same_text_the_one_left_out_is_told(linked, cli):
    (linked / "src/copy.py").write_text((linked / "src/login.py").read_text())
    commit(linked, "copy login")
    both = {"claim": "x", "mark": "holds", "anchors": [ANCHOR | {"file": "src/copy.py"}, ANCHOR], "proofs": [PROOF]}
    [unit] = judge(cli, judged("auth:D001", both))["units"]
    assert [place["file"] for place in unit["gained"]] == ["src/copy.py"]
    [unit] = judge(cli, judged("auth:D001"))["units"]
    assert [place["file"] for place in unit["lost"]] == ["src/copy.py"]


CHECK = {"file": "src/login.py", "start": 8, "end": 9}


@pytest.mark.parametrize("kept", [ANCHOR, CHECK])
def test_a_place_kept_is_not_gained_wherever_it_stands_among_those_left_out(linked, cli, kept):
    claim = {"claim": "x", "mark": "holds", "proofs": [PROOF]}
    judge(cli, judged("auth:D001", claim | {"anchors": [ANCHOR, CHECK]}))
    [unit] = judge(cli, judged("auth:D001", claim | {"anchors": [kept]}))["units"]
    assert (unit["gained"], [place["kind"] for place in unit["lost"]]) == ([], ["anchor"])


def test_the_same_text_sent_from_another_file_is_neither_gained_nor_lost(linked, cli):
    (linked / "src/copy.py").write_text((linked / "src/login.py").read_text())
    commit(linked, "copy login")
    copy = {"claim": "x", "mark": "holds", "anchors": [ANCHOR | {"file": "src/copy.py"}], "proofs": [PROOF]}
    [unit] = judge(cli, judged("auth:D001", copy))["units"]
    assert (unit["gained"], unit["lost"]) == ([], [])


@pytest.mark.parametrize(
    ("lines", "lost"),
    [([(4, 5), (8, 9)], 0), ([(1, 9)], 0), ([(4, 8), (8, 9)], 0), ([(4, 8)], 1), ([(4, 5), (9, 9)], 1)],
)
def test_a_place_whose_every_line_is_still_linked_is_not_lost(linked, cli, lines, lost):
    def anchored(*ranges: tuple[int, int]) -> dict:
        anchors = [{"file": "src/login.py", "start": start, "end": end} for start, end in ranges]
        return judged("auth:D001", {"claim": "x", "mark": "holds", "anchors": anchors, "proofs": [PROOF]})

    judge(cli, anchored((4, 9)))
    [unit] = judge(cli, anchored(*lines))["units"]
    assert [(place["kind"], place["lines"]) for place in unit["lost"]] == [("anchor", 6)] * lost


def test_a_proof_whose_every_line_is_in_a_wider_one_is_not_lost(linked, cli):
    file = linked / PROOF["file"]
    file.write_text(file.read_text() + "def test_logout():\n    assert not login('')\n")
    wider = {"claim": "x", "mark": "holds", "anchors": [ANCHOR], "proofs": [PROOF | {"end": 4}]}
    [unit] = judge(cli, judged("auth:D001", wider))["units"]
    assert ([place["lines"] for place in unit["gained"]], unit["lost"]) == ([4], [])


def test_a_widened_place_of_a_stale_unit_is_not_lost_when_its_file_was_renamed(linked, cli):
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    wider = THERE | {"anchors": [{"file": "src/signin.py", "start": 1, "end": 9}]}
    [unit] = judge(cli, judged("auth:D001", wider))["units"]
    assert unit["impact"]["because"] == ["proof_changed"]
    assert [(place["kind"], place["file"]) for place in unit["lost"]] == [("proof", "tests/test_login.py")]


def test_an_anchor_that_is_only_a_proof_now_is_lost(linked, cli):
    test = {"claim": "x", "mark": "holds", "anchors": [ANCHOR, PROOF], "proofs": [PROOF]}
    judge(cli, judged("auth:D001", test))
    [unit] = judge(cli, judged("auth:D001"))["units"]
    assert [(place["kind"], place["file"]) for place in unit["lost"]] == [("anchor", "tests/test_login.py")]


def test_a_proof_that_is_only_an_anchor_now_is_lost(linked, cli):
    test = {"claim": "x", "mark": "holds", "anchors": [ANCHOR, PROOF]}
    [unit] = judge(cli, judged("auth:D001", test))["units"]
    assert [(place["kind"], place["file"]) for place in unit["lost"]] == [("proof", "tests/test_login.py")]


def test_a_proof_a_link_gains_is_told(linked, cli):
    without = {"claim": "x", "mark": "holds", "anchors": [ANCHOR]}
    judge(cli, judged("auth:D001", without))
    [unit] = judge(cli, judged("auth:D001"))["units"]
    assert [(place["kind"], place["file"]) for place in unit["gained"]] == [("proof", "tests/test_login.py")]


def test_a_unit_never_linked_gains_and_loses_nothing(linked, cli):
    [unit] = judge(cli, judged())["units"]
    assert not {"gained", "lost"} & set(unit)


def test_nothing_is_judged_while_any_file_of_the_tree_is_damaged(linked, cli):
    # It may hold a unit that belongs to one of these, so the impact cannot be told.
    for path, text in ((unit_file(linked, "R001"), "not json"), (links_file(linked, "D001"), "{}")):
        was = path.read_text()
        path.write_text(text)
        refused_as_damaged(
            cli("sync", "judge", stdin={"units": [judged("auth:D002")]}), path.relative_to(linked).as_posix()
        )
        path.write_text(was)
    assert state(linked, "D002") == "planned"


def test_the_units_that_wait_are_named_with_the_most_serious_first(linked, cli):
    make_stale(linked)
    for title in ("Three", "Four", "Five"):
        assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": title})[0] == 0
    reply = judge(
        cli,
        judged("auth:D001", confidence="low"),
        judged("auth:D002", {"claim": "x", "mark": "not_built"}),
        judged("auth:D003"),
        judged("auth:D004", {"claim": "x", "mark": "differs", "meant": "y"}, proposal={"statement": "New."}),
        judged("auth:D005", {"claim": "x", "mark": "differs"}),
    )
    assert reply["to_decide"] == ["auth:D005", "auth:D004", "auth:D002", "auth:D001"]


def test_every_record_that_is_not_there_is_named_at_once(linked, cli):
    code, reply = cli("sync", "judge", stdin={"units": [judged("aa:D001"), judged("bb:D001")]})
    assert (code, reply["error"]) == (1, "not_found")
    assert "'aa'" in reply["message"]
    assert "'bb'" in reply["message"]


def test_every_damaged_record_is_named_at_once(linked, cli):
    edit_record(linked, types=["system", "code"])
    assert cli("record", "create", "--under", "auth", stdin=AUTH | {"short_name": "billing"})[0] == 0
    for folder in ("auth", "auth/billing"):
        (linked / "blueprint" / folder / "record.json").write_text("{")
    code, reply = cli("sync", "judge", stdin={"units": [judged("auth:D001"), judged("billing:D001")]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth/record.json" in reply["message"]
    assert "auth/billing/record.json" in reply["message"]


def test_a_write_that_fails_names_the_units_linked_before_it(linked, cli, monkeypatch):
    real = linking.write

    def fails_on_d002(folder: Path, number: str, new: LinksFile) -> bool:
        if number == "D002":
            raise PermissionError(13, "Permission denied")
        return real(folder, number, new)

    make_stale(linked)
    monkeypatch.setattr(linking, "write", fails_on_d002)
    code, reply = cli("sync", "judge", stdin={"units": [judged("auth:D001"), judged("auth:D002")]})
    assert (code, reply["error"]) == (1, "environment")
    assert "auth:D002 could not be written" in reply["message"]
    assert "Written before it: auth:D001" in reply["message"]


def test_every_faulty_judgement_is_told_at_once_and_nothing_is_written(linked, cli):
    wrong = {"claim": "x", "mark": "holds", "anchors": [ANCHOR | {"end": 99}]}
    sent = [judged("auth:D002"), judged("auth:D001", wrong), judged("auth:D009"), judged("auth:R001")]
    code, reply = cli("sync", "judge", stdin={"units": sent})
    assert code == 1
    assert all(name in reply["message"] for name in ("auth:D001", "auth:D009", "auth:R001"))
    # Their codes differ, so the refusal takes the one that says the input is at fault.
    assert reply["error"] == "invalid_input"
    assert state(linked, "D002") == "planned"


def test_a_unit_judged_twice_is_refused(linked, cli):
    code, reply = cli("sync", "judge", stdin={"units": [judged(), judged()]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "judged twice: auth:D002" in reply["message"]


def test_a_unit_that_is_not_there_is_refused_whatever_its_verdict(linked, cli):
    code, reply = cli("sync", "judge", stdin={"units": [judged("auth:D009", {"claim": "x", "mark": "not_built"})]})
    assert (code, reply["error"]) == (1, "not_found")


def test_a_record_whose_file_is_faulty_is_refused(linked, cli):
    (linked / "blueprint" / "auth" / "record.json").write_text("not json")
    assert cli("sync", "judge", stdin={"units": [judged()]})[0] == 1


def test_a_record_that_is_not_there_is_refused(linked, cli):
    assert cli("sync", "judge", stdin={"units": [judged("nobody:D001")]})[1]["error"] == "not_found"


def test_the_table_has_a_row_for_each_unit(linked, cli):
    make_stale(linked)
    conflict = judged("auth:D002", {"claim": "x", "mark": "differs"}, reason="a \\| b")
    lines = judge(cli, judged("auth:D001"), conflict)["table"].splitlines()
    assert lines[0] == "| Unit | Verdict | Sure | Impact | Reason | What happens |"
    assert lines[2:] == [
        "| auth:D001 | in step | high | low | Read. | linked |",
        "| auth:D002 | conflict | high | never linked | a \\\\\\| b | the user decides |",
    ]


def test_the_reply_and_the_table_tell_each_of_several_units_apart(linked, cli):
    make_stale(linked)
    assert cli("unit", "create", "auth", "--kind", "R", stdin=UNIT | {"title": "Three", "of": "D001"})[0] == 0
    unmet = [{"claim": "x", "mark": "differs"}, {"claim": "y", "mark": "not_built"}]
    reply = judge(cli, judged("auth:D001", confidence="medium"), judged("auth:D002", *unmet, confidence="low"))
    told = [(unit["unit"], unit["confidence"], unit.get("unmet")) for unit in reply["units"]]
    assert told == [("auth:D001", "medium", None), ("auth:D002", "low", unmet)]
    assert reply["table"].splitlines()[2:] == [
        "| auth:D001 | in step | medium | high, owns | Read. | waits for the user |",
        "| auth:D002 | conflict | low | never linked | Read. | the user decides |",
    ]


def test_an_extra_argument_is_refused(linked, cli):
    for verb in ("schema", "judge"):
        code, reply = cli("sync", verb, "auth")
        assert (code, reply["error"]) == (1, "invalid_input")
