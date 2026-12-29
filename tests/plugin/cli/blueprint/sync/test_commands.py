import json
from pathlib import Path

import pytest

from blueprint.links.model import LinksFile
from blueprint.unit import linking
from tests.plugin.cli.blueprint.links.support import commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import UNIT, links_file, unit_file

ANCHOR = {"file": "src/login.py", "start": 4, "end": 5}
PROOF = {"file": "tests/test_login.py", "start": 1, "end": 2}


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth with D001 linked, D002 planned and R001; all committed.
    return linked_repo(repo, cli)


def judged(unit: str = "auth:D002", *claims: dict, **fields: object) -> dict:
    claims = claims or ({"claim": "login checks", "mark": "holds", "anchors": [ANCHOR], "proofs": [PROOF]},)
    return {"unit": unit, "confidence": "high", "reason": "Read.", "claims": list(claims)} | fields


def judge(cli, *units: dict, approved: tuple[str, ...] = ()) -> dict:
    flags = [word for name in approved for word in ("--approved", name)]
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
    assert set(reply["actions"]) == {"linked", "ask", "raise"}
    assert set(reply["high_impact"]) == {
        "constraint", "cited", "owns", "anchor_lost", "proof_lost", "proof_changed",
    }  # fmt: skip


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


@pytest.mark.parametrize("claim", [{"claim": "x", "mark": "differs"}, None])
def test_only_a_unit_judged_in_step_can_be_approved(linked, cli, claim):
    sent = judged("auth:D002", claim) if claim else judged("auth:D001")
    code, reply = cli("sync", "judge", "--approved", "auth:D002", stdin={"units": [sent]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "auth:D002" in reply["message"]


@pytest.mark.parametrize(("confidence", "action"), [("high", "linked"), ("medium", "ask")])
def test_a_linked_unit_that_is_not_stale_is_linked_anew_only_when_the_agent_is_sure(linked, cli, confidence, action):
    # Else a link is replaced on an inference. A unit never linked has none to lose.
    [unit] = judge(cli, judged("auth:D001", confidence=confidence))["units"]
    assert (unit["action"], unit["impact"]) == (action, {"level": "low", "because": []})


def test_a_linked_constraint_waits_for_the_user_and_one_never_linked_does_not(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "C", stdin=UNIT | {"title": "Only here"})[0] == 0
    assert judge(cli, judged("auth:C001"))["units"][0]["action"] == "linked"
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


@pytest.mark.parametrize(
    ("claim", "confidence", "action"),
    [
        (THERE, "high", "linked"),
        (THERE, "medium", "ask"),
        # Other lines than the ones that moved, or no proof where there was one: another link, not the same one moved.
        (THERE | {"anchors": [{"file": "src/signin.py", "start": 8, "end": 9}]}, "high", "ask"),
        (THERE | {"proofs": []}, "high", "ask"),
    ],
)
def test_a_unit_is_linked_where_its_code_moved_whatever_depends_on_it(moved, cli, claim, confidence, action):
    assert judge(cli, judged("auth:D001", claim, confidence=confidence))["units"][0]["action"] == action


def test_a_moved_unit_waits_too_while_a_file_cannot_be_read(moved, cli):
    unit_file(moved, "R001").write_text("not json")
    assert judge(cli, judged("auth:D001", THERE))["units"][0]["action"] == "ask"


def test_a_file_that_cannot_be_read_leaves_a_stale_unit_to_the_user_and_makes_the_reply_partial(linked, cli):
    # It may hold a unit that belongs to this one, so the impact cannot be told.
    make_stale(linked)
    unit_file(linked, "R001").write_text("not json")
    reply = judge(cli, judged("auth:D001"), judged("auth:D002"))
    assert (reply["status"], set(reply["faulty"])) == ("partial", {"auth:R001"})
    assert [(unit["action"], unit["written"]) for unit in reply["units"]] == [("ask", False), ("linked", True)]


def test_a_unit_whose_links_file_cannot_be_read_is_not_taken_for_one_never_linked(linked, cli):
    links_file(linked, "D001").write_text("{}")
    [unit] = judge(cli, judged("auth:D001", confidence="medium"))["units"]
    assert (unit["action"], unit["written"]) == ("ask", False)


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


def test_a_faulty_unit_is_repaired_before_it_is_judged(linked, cli):
    unit_file(linked, "D002").write_text(json.dumps({"id": "D002.01"} | UNIT | {"why": ""}))
    code, reply = cli("sync", "judge", stdin={"units": [judged()]})
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "blueprint unit revise auth --unit D002" in reply["hint"]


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


def test_an_extra_argument_is_refused(linked, cli):
    for verb in ("schema", "judge"):
        code, reply = cli("sync", verb, "auth")
        assert (code, reply["error"]) == (1, "invalid_input")
