import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import LINK, LOGIN, commit, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import (
    AUTH,
    NO_DATA,
    SYSTEM,
    UNIT,
    edit_record,
    links_file,
    outline_file,
    record_file,
    refused_as_damaged,
    unit_file,
    write_links,
)


@pytest.fixture
def linked(repo, cli) -> Path:
    return linked_repo(repo, cli)


def check(cli) -> dict:
    code, reply = cli("links", "check")
    assert code == 0, reply
    return reply


def stale(cli) -> dict[str, dict]:
    return {unit["unit"]: unit for unit in check(cli)["stale"]}


def revised(repo: Path, unit: str, **fields: str) -> None:
    path = unit_file(repo, unit)
    path.write_text(json.dumps(json.loads(path.read_text()) | (fields or {"statement": "Reworded."})))


def test_nothing_changed_reports_no_stale_unit_and_lists_the_planned_ones_and_the_spread(linked, cli):
    reply = check(cli)
    assert reply["status"] == "ok"
    assert reply["stale"] == []
    assert reply["planned"] == ["auth:D002"]
    assert reply["records"] == {
        "auth": {"state": "partly_built", "unit_states": {"planned": 1, "implemented": 1, "verified": 0}, "stale": 0}
    }


def test_code_edited_only_below_an_anchor_leaves_its_unit_intact(linked, cli):
    edit(linked, "src/login.py", "return True\n", "return True\n\n\nx = 1\n")
    commit(linked, "below")
    assert check(cli)["stale"] == []


def test_an_edited_anchor_makes_its_unit_stale(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return check(user) and user")
    unit = stale(cli)["auth:D001"]
    assert unit["state"] == "implemented"
    assert unit["reasons"] == ["anchor_changed"]
    assert unit["places"] == [
        {
            "kind": "anchor",
            "file": "src/login.py",
            "name": "login",
            "state": "changed",
            "now": None,
            "was": {"start": 4, "end": 5},
        }
    ]
    assert check(cli)["records"]["auth"]["stale"] == 1


def test_the_check_writes_nothing_of_what_it_found(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert "auth:D001" in stale(cli)
    assert git(linked, "status", "--porcelain").split() == ["M", "src/login.py"]


def test_whitespace_and_a_final_newline_count_as_a_change(linked, cli):
    edit(linked, "tests/test_login.py", "'ann')\n", "'ann')")
    assert stale(cli)["auth:D001"]["reasons"] == ["proof_changed"]


def test_an_anchor_moved_within_its_file_is_found_there(linked, cli):
    edit(linked, "src/login.py", "def login(user):\n    return check(user)\n\n\n", "")
    (linked / "src" / "login.py").write_text(
        (linked / "src" / "login.py").read_text() + "\n\ndef login(user):\n    return check(user)\n"
    )
    assert check(cli)["stale"] == []


def test_a_copy_of_its_lines_in_the_file_leaves_a_unit_in_step(linked, cli):
    # Two runs that say the same are one to a search: the first is named.
    copy = "def login(user):\n    return check(user)\n"
    edit(linked, "src/login.py", "import os\n\n\n", f"{copy}\n\n\n")
    assert check(cli)["stale"] == []
    anchors = cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"]["anchors"]
    assert anchors == [{"file": "src/login.py", "start": 1, "end": 2, "name": "login"}]


def test_lines_with_the_first_line_of_another_place_are_told_apart_by_the_rest(linked, cli):
    edit(linked, "src/login.py", "import os\n\n\n", "def login(user):\n    return None\n\n\n")
    assert check(cli)["stale"] == []
    anchors = cli("record", "show", "auth", "--unit", "D001", "--links")[1]["links"]["D001"]["anchors"]
    assert (anchors[0]["start"], anchors[0]["end"]) == (5, 6)


def test_a_place_changed_since_a_commit_that_never_held_it_has_no_lines(linked, cli):
    # The links file is committed before the code it was linked to, so its baseline has other lines.
    edit(linked, "src/login.py", "return check(user)", "return check(user) or None")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    git(linked, "add", "blueprint")
    git(linked, "commit", "-q", "-m", "records first")
    edit(linked, "src/login.py", "return check(user) or None", "return None")
    [anchor] = stale(cli)["auth:D001"]["places"]
    assert (anchor["state"], anchor["was"]) == ("changed", None)


def test_a_unit_shifted_in_the_commit_that_wrote_its_links_file_is_found_after_a_squash_merge(linked, cli):
    # A squash merge lands the links file with code a later commit of its branch moved (links:D006).
    main = branch(linked)
    git(linked, "checkout", "-q", "-b", "feat")
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    commit(linked, "link D002")
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    commit(linked, "shift login")
    git(linked, "checkout", "-q", main)
    git(linked, "merge", "-q", "--squash", "feat")
    git(linked, "commit", "-q", "-m", "squash")
    assert check(cli)["stale"] == []


def test_a_deleted_test_loses_the_proof(linked, cli):
    (linked / "tests" / "test_login.py").unlink()
    commit(linked, "drop the test")
    assert stale(cli)["auth:D001"]["reasons"] == ["proof_lost"]


def test_a_stale_unit_has_its_impact_with_why_it_is_high(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert stale(cli)["auth:D001"]["impact"] == {"level": "low", "because": []}
    edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    assert stale(cli)["auth:D001"]["impact"] == {"level": "high", "because": ["proof_changed"]}


def test_each_stale_unit_has_the_impact_of_its_own_whichever_record_it_is_in(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    assert cli("unit", "create", "billing", "--kind", "D", stdin=UNIT)[0] == 0
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Salt them", "of": "D001"})[0] == 0
    edit(linked, "src/login.py", "return check(user)", "return None")
    impact = {name: unit["impact"]["because"] for name, unit in stale(cli).items()}
    assert impact == {"auth:D001": ["owns"], "billing:D001": []}


@pytest.mark.parametrize("field", ["title", "statement"])
def test_a_reworded_unit_is_stale_until_it_is_linked_again_each_time(linked, cli, field):
    # The second time too, with no commit between: the wording is compared, not a revision.
    for text in ("Once.", "Twice."):
        assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {field: text})[0] == 0
        assert stale(cli)["auth:D001"]["reasons"] == ["unit_revised"]
        assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
        assert stale(cli) == {}


def test_a_new_why_or_another_place_in_the_outline_leaves_the_unit_intact(linked, cli):
    moved = UNIT | {"why": "Another reason.", "topic": "scope"}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=moved)[0] == 0
    assert stale(cli) == {}


@pytest.mark.parametrize("place", [{"topic": "interface", "section": "failure"}, {"of": "D002"}])
def test_a_unit_moved_to_a_section_or_under_another_unit_stays_intact(linked, cli, place):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["command"]}))
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | place)
    assert code == 0, reply
    assert stale(cli) == {}


@pytest.mark.parametrize(("before", "after"), [("Plain.", "As [[D002]] says."), ("As [[D002]] says.", "Plain.")])
def test_a_why_that_cites_another_unit_than_before_makes_its_unit_stale(linked, cli, before, after):
    # Else a unit cited since would be reworded unseen, and one no longer cited would still count.
    for why in (before, after):
        assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"why": why})[0] == 0
        if why == before:
            assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
            assert stale(cli) == {}
    assert stale(cli)["auth:D001"]["reasons"] == ["unit_revised"]


def test_a_reworded_cited_unit_makes_the_unit_stale(linked, cli):
    cites = UNIT | {"statement": "As [[D002]] says."}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=cites)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    commit(linked, "cite D002")
    assert check(cli)["stale"] == []
    revised(linked, "D002")
    unit = stale(cli)["auth:D001"]
    assert unit["reasons"] == ["cited_unit_revised"]
    assert unit["cited"] == [{"unit": "auth:D002", "gone": False}]


def test_of_several_cited_units_only_the_reworded_one_is_named(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Salt them"})[0] == 0
    cites = UNIT | {"statement": "As [[D002]] and [[D003]] say."}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=cites)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    revised(linked, "D003")
    unit = stale(cli)["auth:D001"]
    assert unit["reasons"] == ["cited_unit_revised"]
    assert unit["cited"] == [{"unit": "auth:D003", "gone": False}]


def test_every_reworded_cited_unit_is_named_and_the_first_alone_makes_a_unit_stale(linked, cli):
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Salt them"})[0] == 0
    cites = UNIT | {"statement": "As [[D002]] and [[D003]] say."}
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=cites)[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    revised(linked, "D002")
    assert stale(cli)["auth:D001"]["cited"] == [{"unit": "auth:D002", "gone": False}]
    revised(linked, "D003")
    assert [unit["unit"] for unit in stale(cli)["auth:D001"]["cited"]] == ["auth:D002", "auth:D003"]


def test_the_planned_units_of_every_record_are_listed(linked, cli):
    edit_record(linked, types=["system", "code"])
    for name in ("billing", "mail"):
        cli("record", "create", "--under", "auth", stdin=AUTH | {"name": name.title(), "short_name": name})
        assert cli("unit", "create", name, "--kind", "D", stdin=UNIT)[0] == 0
    assert cli("unit", "create", "mail", "--kind", "D", stdin=UNIT | {"title": "Send them"})[0] == 0
    assert check(cli)["planned"] == ["billing:D001", "mail:D001", "mail:D002"]


@pytest.mark.parametrize("line", ["return check(user)", "return True"])
def test_a_change_to_any_one_of_a_units_places_makes_it_stale(linked, cli, line):
    places = [*LINK["anchors"], {"file": "src/login.py", "start": 8, "end": 9}]
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"anchors": places})[0] == 0
    edit(linked, "src/login.py", line, "return None")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_each_reason_a_unit_is_stale_is_given_when_several_hold(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"statement": "As [[D002]] says."})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    commit(linked, "cite D002")
    edit(linked, "src/login.py", "return check(user)", "return None")
    (linked / "tests" / "test_login.py").unlink()
    revised(linked, "D001", title="Use passkeys")
    revised(linked, "D002")
    reasons = stale(cli)["auth:D001"]["reasons"]
    assert sorted(reasons) == ["anchor_changed", "cited_unit_revised", "proof_lost", "unit_revised"]


def test_every_damaged_unit_and_links_file_of_the_tree_stops_the_check(linked, cli):
    write_links(linked, "D002", "{}")
    refused_as_damaged(cli("links", "check"), "blueprint/auth/.links/D002.links.json")
    unit_file(linked, "D001").write_text("not json")
    refused_as_damaged(cli("links", "check"), "blueprint/auth/D001.json", "blueprint/auth/.links/D002.links.json")


def test_a_damaged_file_a_command_does_not_read_does_not_stop_it(linked, cli):
    outline_file(linked).write_text("{")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert cli("unit", "remove", "auth", "--unit", "R001")[0] == 0
    for command in (("links", "check"), ("links", "show", "src/login.py"), ("verify", "show"), ("badge", "show")):
        assert cli(*command)[0] == 0
    assert cli("outline", "revise", "auth", stdin={})[0] == 0
    write_links(linked, "D001", "{")
    assert cli("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Pepper them"})[0] == 0
    commit(linked, "D003")
    assert cli("unit", "remove", "auth", "--unit", "D003")[0] == 0
    assert cli("unit", "revise", "auth", "--unit", "D002", stdin=UNIT | {"title": "Salt them"})[0] == 0
    assert cli("outline", "revise", "auth", stdin={"not_applicable": [NO_DATA]})[0] == 0


@pytest.mark.parametrize("unit", ["R001", "D009"])
def test_a_damaged_links_file_with_no_unit_to_belong_to_does_not_stop_the_check(linked, cli, unit):
    write_links(linked, unit, "{")
    assert check(cli)["stale"] == []


def test_the_damaged_files_of_every_record_are_named_with_the_command_for_each(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    unit_file(linked, "D002").write_text("{")
    unit_file(linked, "D001", "auth/billing").write_text("{")
    refused_as_damaged(cli("links", "check"), "blueprint/auth/D002.json", "blueprint/auth/billing/D001.json")


def test_a_systems_spread_comes_from_its_components_and_its_own_linked_units_are_checked(linked, cli):
    # D001 of auth is linked, and D002 is not: a system's unit without a link is not a planned one.
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    cli("unit", "create", "billing", "--kind", "D", stdin=UNIT)
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    edit(linked, "src/login.py", "return check(user)", "return None")
    reply = check(cli)
    assert [unit["unit"] for unit in reply["stale"]] == ["auth:D001", "billing:D001"]
    assert reply["planned"] == []
    assert reply["system_unlinked"] == ["auth:D002"]
    spread = {"state": "partly_built", "unit_states": {"planned": 0, "implemented": 1, "verified": 0}}
    assert "not of its own units" in reply["records"]["auth"].pop("state_of")
    assert reply["records"] == {"auth": spread | {"stale": 2}, "billing": spread | {"stale": 1}}


def test_the_units_of_systems_never_linked_are_named_apart_from_the_planned_ones(linked, cli):
    # Those of every system, constraints too; no rejected approach, and none of a component.
    assert check(cli)["system_unlinked"] == []
    edit_record(linked, types=["system", "code"])
    for name, types in (("mail", ["system"]), ("billing", ["code"])):
        sent = AUTH | {"name": name.title(), "short_name": name, "types": types}
        assert cli("record", "create", "--under", "auth", stdin=sent)[0] == 0
        for kind in ("D", "C", "R"):
            assert cli("unit", "create", name, "--kind", kind, stdin=UNIT)[0] == 0
    reply = check(cli)
    assert reply["system_unlinked"] == ["auth:D002", "mail:C001", "mail:D001"]
    assert reply["planned"] == ["billing:C001", "billing:D001"]


def test_a_reworded_unit_of_a_system_makes_none_of_the_units_beneath_stale_but_those_that_cite_it(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    for number, fields in (("D001", {}), ("D002", {"title": "Bill", "why": "As [[auth:D001]] says."})):
        assert cli("unit", "create", "billing", "--kind", "D", stdin=UNIT | fields)[0] == 0
        assert cli("unit", "link", "billing", "--unit", number, stdin=LINK)[0] == 0
    revised(linked, "D001")
    assert stale(cli).keys() == {"auth:D001", "billing:D002"}


def test_a_check_writes_no_lines_anew_for_a_unit_that_only_shifted(linked, cli):
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    assert check(cli)["stale"] == []
    assert git(linked, "status", "--porcelain").split() == ["M", "src/login.py"]


def test_a_why_that_cites_one_unit_in_place_of_another_makes_its_unit_stale(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"why": "As [[D002]] says."})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"why": "As [[R001]] says."})[0] == 0
    assert stale(cli)["auth:D001"]["reasons"] == ["unit_revised"]


def test_the_baseline_is_that_of_the_units_own_links_file(linked, cli):
    # Another unit linked after the rename says nothing of where the file of this one went.
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    other = {"anchors": [{"file": "tests/test_login.py", "start": 1, "end": 2}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=other)[0] == 0
    commit(linked, "link D002")
    reply = check(cli)
    assert (reply["stale"], [unit["unit"] for unit in reply["moved"]]) == ([], ["auth:D001"])


def test_a_damaged_links_file_of_a_systems_unit_stops_the_check(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    write_links(linked, "D002", "{}")
    refused_as_damaged(cli("links", "check"), "blueprint/auth/.links/D002.links.json")


def test_a_cited_unit_that_is_gone_counts_as_revised(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"statement": "As [[D002]] says."})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    commit(linked, "cite D002")
    unit_file(linked, "D002").unlink()
    assert stale(cli)["auth:D001"]["cited"] == [{"unit": "auth:D002", "gone": True}]


def test_a_cited_unit_that_is_gone_gives_no_reason_of_its_own(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"statement": "As [[D002]] says."})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    unit_file(linked, "D002").unlink()
    assert stale(cli)["auth:D001"]["reasons"] == ["cited_unit_revised"]


@pytest.mark.parametrize("command", [("links", "check"), ("badge", "show"), ("verify", "show")])
def test_units_are_counted_only_once_every_record_file_can_be_used(linked, cli, command):
    # It says whether the record is a system, whose own units are not planned ones (links:D042).
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    record_file(linked).write_text("<<<<<<< not json")
    code, reply = cli(*command)
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    assert "blueprint/auth/record.json" in reply["message"]


@pytest.mark.parametrize("command", [("links", "check"), ("badge", "show"), ("verify", "show")])
def test_units_are_counted_while_a_counter_is_too_low(linked, cli, command):
    edit_record(linked, next_number={"D": 1, "C": 1, "R": 1})
    code, reply = cli(*command)
    assert code == 0, reply


def test_units_are_not_counted_while_the_record_file_of_a_later_record_cannot_be_used(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    (linked / "blueprint" / "auth" / "billing" / "record.json").write_text("{")
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "invalid_input"), reply
    assert "billing/record.json" in reply["message"]


def test_two_records_with_one_short_name_are_refused(linked, cli):
    copy = linked / "blueprint" / "auth" / "auth"
    copy.mkdir()
    (copy / "record.json").write_text((linked / "blueprint" / "auth" / "record.json").read_text())
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "conflict")


def test_a_stale_verified_unit_keeps_its_state(linked, cli):
    path = links_file(linked, "D001")
    path.write_text(json.dumps(json.loads(path.read_text()) | {"state": "verified"}))
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert stale(cli)["auth:D001"]["state"] == "verified"


def test_a_unit_cited_in_another_record_is_found_there_and_one_whose_record_is_gone_counts_as_revised(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    for short_name in ("billing", "pay"):
        cli("record", "create", "--under", "auth", stdin=AUTH | {"name": short_name, "short_name": short_name})
    cli("unit", "create", "pay", "--kind", "D", stdin=UNIT)
    cli("unit", "create", "billing", "--kind", "D", stdin=UNIT | {"statement": "As [[pay:D001]] says."})
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    assert check(cli)["stale"] == []
    shutil.rmtree(linked / "blueprint" / "auth" / "pay")
    assert stale(cli)["billing:D001"]["cited"] == [{"unit": "pay:D001", "gone": True}]


def test_a_unit_file_that_holds_no_id_of_its_own_is_damaged_and_not_taken_for_reworded(linked, cli):
    held = {"id": "D009", "title": "x", "statement": "x", "why": "x"}
    unit_file(linked, "D001").write_text(json.dumps(held))
    refused_as_damaged(cli("links", "check"), "blueprint/auth/D001.json")


def test_a_symlink_in_place_of_an_anchored_file_loses_the_anchor(linked, cli):
    (linked / "src" / "copy.py").write_text(LOGIN)
    (linked / "src" / "login.py").unlink()
    (linked / "src" / "login.py").symlink_to("copy.py")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_lost"]


def test_an_extra_argument_is_refused(linked, cli):
    code, reply = cli("links", "check", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("import os\n", "import os\nimport sys\n\n"),
        ("import os\n\n", ""),
        ("return True\n", "return True\n\n\nx = 1\n"),
    ],
)
def test_code_edited_only_above_or_below_an_anchor_leaves_its_unit_intact(linked, cli, old, new):
    edit(linked, "src/login.py", old, new)
    commit(linked, "elsewhere")
    assert check(cli)["stale"] == []


def test_an_anchor_edited_after_it_moved_makes_its_unit_stale(linked, cli):
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    commit(linked, "shift")
    edit(linked, "src/login.py", "return check(user)", "return check(user) and user")
    commit(linked, "change login")
    commit(linked, "later")
    unit = stale(cli)["auth:D001"]
    assert unit["state"] == "implemented"
    assert unit["reasons"] == ["anchor_changed"]
    assert unit["places"] == [
        {
            "kind": "anchor",
            "file": "src/login.py",
            "name": "login",
            "state": "changed",
            "now": None,
            "was": {"start": 4, "end": 5},
        }
    ]
    assert check(cli)["records"]["auth"]["stale"] == 1


def test_a_renamed_file_moves_its_anchor_and_the_unit_stays_intact(linked, cli):
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    assert check(cli)["stale"] == []


def test_a_renamed_and_shifted_anchor_is_followed(linked, cli):
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "src/signin.py", "import os\n", "import os\nimport re\n")
    commit(linked, "rename and shift")
    assert check(cli)["stale"] == []
    edit(linked, "src/signin.py", "return check(user)", "return None")
    unit = stale(cli)["auth:D001"]
    assert unit["reasons"] == ["anchor_changed"]
    assert (unit["places"][0]["state"], unit["places"][0]["now"]) == ("changed", None)


CHECK = "def check(user):\n    return True\n"
LONG = "def login(user):\n    found = check(user)\n    return found\n"
LONG_LINK = {"anchors": [{"file": "src/login.py", "start": 1, "end": 3}], "proofs": LINK["proofs"]}


@pytest.fixture
def long(linked, cli) -> Path:
    # login takes three lines, the fewest that are looked for in other files.
    (linked / "src" / "login.py").write_text(f"{LONG}\n\n{CHECK}")
    commit(linked, "longer")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LONG_LINK)[0] == 0
    commit(linked, "link it")
    return linked


def split(repo: Path, to: str = "src/enter.py", *, committed: bool = True) -> None:
    # login moves out of login.py as it was, and login.py stays.
    (repo / "src" / "login.py").write_text(CHECK)
    (repo / to).write_text(f"import login\n\n\n{LONG}")
    git(repo, "add", "-A")
    if committed:
        commit(repo, "split")


@pytest.mark.parametrize("committed", [True, False])
def test_lines_moved_to_another_file_as_they_were_leave_their_unit_intact_and_are_named(long, cli, committed):
    split(long, committed=committed)
    reply = check(cli)
    assert reply["stale"] == []
    [unit] = reply["moved"]
    assert unit["unit"] == "auth:D001"
    [anchor] = unit["places"]
    assert (anchor["state"], anchor["now"]) == ("moved", {"file": "src/enter.py", "start": 4, "end": 6})


def test_lines_moved_to_a_file_that_was_there_before_are_found_in_it(long, cli):
    (long / "src" / "enter.py").write_text("import login\n\n\nx = 1\n")
    commit(long, "enter")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LONG_LINK | {"proofs": []})[0] == 0
    commit(long, "link again")
    split(long)
    [unit] = check(cli)["moved"]
    assert unit["places"][0]["now"] == {"file": "src/enter.py", "start": 4, "end": 6}


def test_lines_moved_into_a_file_renamed_since_are_found_under_the_name_and_suffix_it_has_now(long, cli):
    rest = "".join(f"x{n} = {n}\n" for n in range(20))
    (long / "src" / "enter.txt").write_text(rest)
    commit(long, "enter")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LONG_LINK | {"proofs": []})[0] == 0
    commit(long, "link again")
    git(long, "mv", "src/enter.txt", "src/enter.py")
    (long / "src" / "enter.py").write_text(rest + LONG)
    edit(long, "src/login.py", LONG, "")
    [unit] = check(cli)["moved"]
    assert unit["places"][0]["now"] == {"file": "src/enter.py", "start": 21, "end": 23}


def test_lines_that_shifted_in_their_file_are_found_there_though_another_file_has_a_new_copy(long, cli):
    (long / "src" / "login.py").write_text(f"import os\n\n\n{LONG}\n\n{CHECK}")
    (long / "src" / "enter.py").write_text(LONG)
    commit(long, "shift and copy")
    reply = check(cli)
    assert (reply["stale"], reply["moved"]) == ([], [])


def test_a_renamed_file_is_named_among_the_moved_ones(linked, cli):
    git(linked, "mv", "src/login.py", "src/signin.py")
    reply = check(cli)
    assert reply["stale"] == []
    assert [unit["unit"] for unit in reply["moved"]] == ["auth:D001"]


def test_every_moved_place_of_every_unit_is_named_a_proof_too(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    commit(linked, "link D002")
    rename_both(linked)
    moved = {unit["unit"]: [place["kind"] for place in unit["places"]] for unit in check(cli)["moved"]}
    assert moved == {"auth:D001": ["anchor", "proof"], "auth:D002": ["anchor", "proof"]}


def test_a_renamed_file_is_looked_in_before_the_others(long, cli):
    git(long, "mv", "src/login.py", "src/signin.py")
    (long / "src" / "enter.py").write_text(LONG)
    commit(long, "rename and copy")
    [unit] = check(cli)["moved"]
    assert unit["places"][0]["now"] == {"file": "src/signin.py", "start": 1, "end": 3}


def test_lines_moved_to_another_file_on_a_branch_after_linking_are_lost_after_a_squash_merge(long, cli):
    # As for a renamed file (links:C003): in the squash commit the lines are where they went already.
    main = git(long, "branch", "--show-current")
    git(long, "checkout", "-q", "-b", "feat")
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LONG_LINK)[0] == 0
    commit(long, "link D002")
    split(long)
    assert check(cli)["stale"] == []
    git(long, "checkout", "-q", main)
    git(long, "merge", "-q", "--squash", "feat")
    git(long, "commit", "-q", "-m", "squash")
    assert stale(cli)["auth:D002"]["reasons"] == ["anchor_changed"]
    (moved, *_) = LONG_LINK["anchors"]
    again = LONG_LINK | {"anchors": [moved | {"file": "src/enter.py", "start": 4, "end": 6}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=again)[0] == 0
    assert "auth:D002" not in stale(cli)


def test_lines_moved_to_another_file_are_listed_there_when_their_unit_is_stale(long, cli):
    split(long, committed=False)
    edit(long, "tests/test_login.py", "'ann'", "'bob'")
    commit(long, "split")

    reply = check(cli)

    [unit] = reply["stale"]
    assert (unit["reasons"], reply["moved"]) == (["proof_changed"], [])
    [anchor] = [place for place in unit["places"] if place["kind"] == "anchor"]
    assert (anchor["state"], anchor["now"]) == ("moved", {"file": "src/enter.py", "start": 4, "end": 6})


def test_lines_moved_and_edited_make_their_unit_stale(long, cli):
    split(long)
    edit(long, "src/enter.py", "return found", "return not found")
    commit(long, "edit")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


@pytest.mark.parametrize("again", ["src/again.py", "src/enter.py"])
def test_lines_that_now_stand_twice_are_not_guessed_at(long, cli, again):
    split(long)
    with (long / again).open("a") as file:
        file.write(LONG)
    commit(long, "twice")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_a_copy_that_stood_there_before_is_not_where_the_lines_went(long, cli):
    # Its file changed since the unit was linked, though not by taking the lines in.
    (long / "src" / "old.py").write_text(LONG)
    commit(long, "a copy")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LONG_LINK | {"proofs": []})[0] == 0
    commit(long, "link again")
    (long / "src" / "old.py").write_text(f"# old\n{LONG}")
    edit(long, "src/login.py", "return found", "return None")
    commit(long, "edit")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_a_copy_that_stood_in_a_file_renamed_since_is_not_where_the_lines_went(long, cli):
    (long / "src" / "old.py").write_text(LONG)
    commit(long, "a copy")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LONG_LINK | {"proofs": []})[0] == 0
    commit(long, "link again")
    git(long, "mv", "src/old.py", "src/older.py")
    edit(long, "src/login.py", "return found", "return None")
    commit(long, "rename the copy and edit")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


@pytest.mark.parametrize("copy", ["NOTES.md", "src/untracked.py"])
def test_a_copy_in_another_kind_of_file_or_one_git_does_not_hold_is_not_where_the_lines_went(long, cli, copy):
    if copy == "NOTES.md":
        (long / copy).write_text(LONG)
    edit(long, "src/login.py", "return found", "return None")
    commit(long, "edit")
    if copy != "NOTES.md":
        (long / copy).write_text(LONG)
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_a_place_of_two_lines_is_not_looked_for_in_other_files(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    (linked / "src" / "enter.py").write_text("def login(user):\n    return check(user)\n")
    commit(linked, "by chance")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_a_deleted_file_loses_the_anchor_and_removed_lines_change_it(linked, cli):
    edit(linked, "src/login.py", "def login(user):\n    return check(user)\n", "")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]
    (linked / "src" / "login.py").unlink()
    unit = stale(cli)["auth:D001"]
    assert unit["reasons"] == ["anchor_lost"]
    [anchor] = unit["places"]
    assert (anchor["state"], anchor["now"], anchor["was"]) == ("lost", None, {"start": 4, "end": 5})


def test_a_links_file_not_committed_is_checked_against_the_working_tree(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    assert "auth:D002" not in stale(cli)
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert set(stale(cli)) == {"auth:D001", "auth:D002"}


def test_a_links_file_committed_before_the_code_it_was_linked_against_still_reads_intact(linked, cli):
    # The lines are in their file, so git is not asked (links:D006).
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    shifted = LINK | {"anchors": [{"file": "src/login.py", "start": 5, "end": 6}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=shifted)[0] == 0
    git(linked, "add", "blueprint")
    git(linked, "commit", "-q", "-m", "records first")
    commit(linked, "code second")
    assert "auth:D002" not in stale(cli)


def test_only_the_places_that_changed_or_moved_are_listed_for_a_stale_unit(linked, cli):
    edit(linked, "src/login.py", "import os\n", "import os\nimport re\n")
    edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    places = stale(cli)["auth:D001"]["places"]
    assert [(place["kind"], place["state"]) for place in places] == [("proof", "changed")]


def test_every_place_that_changed_is_listed_with_the_lines_it_had(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    places = stale(cli)["auth:D001"]["places"]
    assert [(place["kind"], place["was"]) for place in places] == [
        ("anchor", {"start": 4, "end": 5}),
        ("proof", {"start": 1, "end": 2}),
    ]


def test_a_moved_place_of_a_stale_unit_is_listed_under_its_new_name(linked, cli):
    git(linked, "mv", "src/login.py", "src/signin.py")
    edit(linked, "tests/test_login.py", "'ann'", "'bob'")
    anchor = stale(cli)["auth:D001"]["places"][0]
    assert (anchor["state"], anchor["now"]) == ("moved", {"file": "src/signin.py", "start": 4, "end": 5})
    assert "was" not in anchor


def test_a_file_renamed_after_its_links_file_was_merged_in_is_found(linked, cli):
    # The baseline is the commit git names for the links file alone, through the merge that brought it in: from
    # there git sees the rename made on the other side (links:D038).
    main = git(linked, "branch", "--show-current")
    git(linked, "checkout", "-q", "-b", "feat")
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    commit(linked, "feat links D002")
    git(linked, "checkout", "-q", main)
    (linked / "other.py").write_text("y = 1\n")
    commit(linked, "main moves on")
    git(linked, "merge", "-q", "--no-edit", "feat")
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    assert check(cli)["stale"] == []


def test_a_file_renamed_on_main_before_a_branch_that_linked_it_was_merged_in_is_found(linked, cli):
    # The merge took the links file from the branch, whose commit still has the file under its old name (links:D038).
    main = branch(linked)
    git(linked, "checkout", "-q", "-b", "feat")
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    commit(linked, "feat links D002")
    git(linked, "checkout", "-q", main)
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    git(linked, "merge", "-q", "--no-edit", "feat")
    assert check(cli)["stale"] == []


def branch(repo: Path) -> str:
    return git(repo, "branch", "--show-current")


def rename_both(repo: Path) -> None:
    git(repo, "mv", "src/login.py", "src/signin.py")
    git(repo, "mv", "tests/test_login.py", "tests/test_signin.py")
    edit(repo, "src/signin.py", "import os\n", "import os\nimport re\n")
    edit(repo, "tests/test_signin.py", "def test_login", "import re\n\n\ndef test_login")


@pytest.mark.parametrize(("key", "value"), [("diff.renames", "false"), ("diff.renameLimit", "1")])
def test_a_git_setting_does_not_change_where_a_renamed_place_is_found(linked, cli, key, value):
    # Two files renamed and edited, so git must find renames it cannot match exactly (links:D036).
    rename_both(linked)
    commit(linked, "rename both")
    git(linked, "config", key, value)
    assert check(cli)["stale"] == []


def test_git_that_cannot_run_in_the_folder_is_refused(linked, cli):
    (linked / "src" / "login.py").unlink()
    shutil.rmtree(linked / ".git")
    (linked / ".git").mkdir()
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")
    assert reply["message"].startswith("git rev-parse failed")


def test_a_shallow_clone_is_refused_only_when_a_file_must_be_found_in_history(linked, tmp_path, cli, monkeypatch):
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{linked}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")
    assert "fetch-depth 0" in reply["hint"]
    git(clone, "mv", "src/signin.py", "src/login.py")
    assert check(cli)["stale"] == []


def test_a_shallow_clone_is_refused_when_lines_must_be_looked_for_in_the_files_that_changed(
    long, tmp_path, cli, monkeypatch
):
    edit(long, "src/login.py", "return found", "return None")
    commit(long, "edit")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{long}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")


def test_a_shallow_clone_is_refused_when_one_or_two_lines_are_not_in_their_file(linked, tmp_path, cli, monkeypatch):
    # They are looked for nowhere else, but the reply names their baseline and where they stood there.
    edit(linked, "src/login.py", "return check(user)", "return None")
    commit(linked, "edit")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{linked}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")


def test_a_shallow_clone_is_refused_when_a_unit_is_stale_only_by_its_wording(linked, tmp_path, cli, monkeypatch):
    # Every line is in its file, but the baseline named would be the clone's own first commit.
    commit(linked, "later")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{linked}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    assert check(cli)["stale"] == []
    revised(clone, "D001")
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")


def test_a_shallow_clone_is_refused_though_its_own_commit_shows_where_a_file_went(linked, tmp_path, cli, monkeypatch):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{linked}", str(clone)], check=True)
    monkeypatch.chdir(clone)
    git(clone, "mv", "src/login.py", "src/signin.py")
    code, reply = cli("links", "check")
    assert (code, reply["error"]) == (1, "environment")


def test_a_repository_with_no_commit_checks_against_the_working_tree(repo, cli):
    git(repo, "init", "-q")
    cli("tree", "init", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", "a.py")
    assert (
        cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": [{"file": "a.py", "start": 1, "end": 1}]})[0]
        == 0
    )
    (repo / "a.py").write_text("x = 2\n")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_changed"]


def test_a_links_file_git_never_held_has_no_baseline(repo, cli):
    git(repo, "init", "-q")
    (repo / ".gitignore").write_text(".links/\n")
    cli("tree", "init", stdin=AUTH)
    cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    (repo / "a.py").write_text("x = 1\n")
    commit(repo, "code")
    assert (
        cli("unit", "link", "auth", "--unit", "D001", stdin={"anchors": [{"file": "a.py", "start": 1, "end": 1}]})[0]
        == 0
    )
    git(repo, "mv", "a.py", "b.py")
    assert stale(cli)["auth:D001"]["reasons"] == ["anchor_lost"]


def test_lines_enough_to_look_for_are_lost_with_their_file_when_no_commit_holds_the_links_file(long, cli):
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LONG_LINK)[0] == 0
    git(long, "mv", "src/login.py", "src/signin.py")
    unit = stale(cli)["auth:D002"]
    assert (unit["reasons"], unit["baseline"]) == (["anchor_lost"], None)


def test_a_staged_rename_is_found_from_a_links_file_not_committed(linked, cli):
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"proofs": []})[0] == 0
    git(linked, "mv", "src/login.py", "src/signin.py")
    assert check(cli)["stale"] == []


def test_a_file_renamed_on_a_branch_after_linking_is_lost_after_a_squash_merge(linked, cli):
    # A known limit (links:C003): the squash commit is the baseline, and in it the file already has its new name.
    main = git(linked, "branch", "--show-current")
    git(linked, "checkout", "-q", "-b", "feat")
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=LINK)[0] == 0
    commit(linked, "link D002")
    git(linked, "mv", "src/login.py", "src/signin.py")
    commit(linked, "rename")
    assert check(cli)["stale"] == []
    git(linked, "checkout", "-q", main)
    git(linked, "merge", "-q", "--squash", "feat")
    git(linked, "commit", "-q", "-m", "squash")
    assert stale(cli)["auth:D002"]["reasons"] == ["anchor_lost"]


def test_a_stale_unit_names_its_baseline_and_none_of_its_files_when_the_change_is_committed(linked, cli):
    link = git(linked, "rev-parse", "HEAD")
    edit(linked, "src/login.py", "return check(user)", "return None")
    commit(linked, "change login")
    unit = stale(cli)["auth:D001"]
    assert (unit["baseline"], unit["uncommitted"]) == (link, [])
    log = git(linked, "log", "--format=%s", f"{unit['baseline']}..HEAD", "--", "src/login.py")
    assert log == "change login"


def test_a_stale_unit_names_its_files_with_a_change_not_committed_yet(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    (linked / "tests" / "test_login.py").unlink()
    assert stale(cli)["auth:D001"]["uncommitted"] == ["src/login.py", "tests/test_login.py"]


def test_a_stale_unit_names_each_of_its_files_and_the_one_its_code_went_to(long, cli):
    for file in ("src/other.py", "tests/test_other.py"):
        (long / file).write_text("x = 1\n")
    commit(long, "more code")
    more = {
        "anchors": [*LONG_LINK["anchors"], {"file": "src/other.py", "start": 1, "end": 1}],
        "proofs": [*LONG_LINK["proofs"], {"file": "tests/test_other.py", "start": 1, "end": 1}],
    }
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=more)[0] == 0
    commit(long, "link more")
    split(long, committed=False)
    for file in ("src/other.py", "tests/test_other.py"):
        (long / file).write_text("x = 2\n")
    named = ["src/enter.py", "src/login.py", "src/other.py", "tests/test_other.py"]
    assert stale(cli)["auth:D001"]["uncommitted"] == named


def test_a_stale_unit_names_its_own_file_and_a_staged_one_under_its_new_name(linked, cli):
    revised(linked, "D001")
    git(linked, "mv", "src/login.py", "src/auth.py")
    assert stale(cli)["auth:D001"]["uncommitted"] == ["blueprint/auth/D001.json", "src/auth.py", "src/login.py"]


def test_a_file_renamed_in_the_working_tree_alone_is_named_under_both_its_names(linked, cli):
    revised(linked, "D001")
    (linked / "src" / "login.py").rename(linked / "src" / "auth.py")
    git(linked, "add", "--intent-to-add", "src/auth.py")
    assert stale(cli)["auth:D001"]["uncommitted"] == ["blueprint/auth/D001.json", "src/auth.py", "src/login.py"]


@pytest.mark.parametrize(("committed", "named"), [(True, ["src/auth.py"]), (False, ["src/auth.py", "src/login.py"])])
def test_a_renamed_file_is_named_by_its_new_name_also_when_the_linked_lines_were_edited(linked, cli, committed, named):
    steps = "\n".join(f"STEP_{number} = {number}" for number in range(20))  # so that git sees a rename
    source = linked / "src" / "login.py"
    source.write_text(f"{source.read_text()}\n{steps}\n")
    commit(linked, "more steps")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"proofs": []})[0] == 0
    commit(linked, "link again")
    git(linked, "mv", "src/login.py", "src/auth.py")
    if committed:
        commit(linked, "rename")
    edit(linked, "src/auth.py", "return check(user)", "return None")
    unit = stale(cli)["auth:D001"]
    assert (unit["reasons"], unit["uncommitted"]) == (["anchor_changed"], named)


def test_a_stale_unit_git_does_not_hold_names_its_file_and_not_the_baseline_of_a_unit_it_cites(linked, cli):
    record = linked / "blueprint" / "auth" / "record.json"
    record.write_text(json.dumps(json.loads(record.read_text()) | {"types": ["system", "code"]}))
    commit(linked, "a system")
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "pay", "short_name": "pay"})
    cli("unit", "create", "pay", "--kind", "D", stdin=UNIT | {"statement": "As [[auth:D001]] says."})
    assert cli("unit", "link", "pay", "--unit", "D001", stdin=LINK)[0] == 0
    edit(linked, "src/login.py", "return check(user)", "return None")
    unit = stale(cli)["pay:D001"]
    assert (unit["baseline"], unit["uncommitted"]) == (None, ["blueprint/auth/pay/D001.json", "src/login.py"])


def test_a_change_that_is_only_staged_is_named(linked, cli):
    edit(linked, "src/login.py", "return check(user)", "return None")
    git(linked, "add", "src/login.py")
    assert stale(cli)["auth:D001"]["uncommitted"] == ["src/login.py"]


def test_a_links_file_that_is_staged_keeps_the_baseline_of_the_commit_that_last_wrote_it(linked, cli):
    link = git(linked, "rev-parse", "HEAD")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"proofs": []})[0] == 0
    git(linked, "add", "-A")
    edit(linked, "src/login.py", "return check(user)", "return None")
    assert stale(cli)["auth:D001"]["baseline"] == link


def test_a_unit_linked_again_but_not_committed_names_the_commit_that_last_wrote_its_file(linked, cli):
    link = git(linked, "rev-list", "-1", "HEAD", "--", "blueprint/auth/.links/D001.links.json")
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK | {"proofs": []})[0] == 0
    edit(linked, "src/login.py", "return check(user)", "return None")
    unit = stale(cli)["auth:D001"]
    assert unit["baseline"] == link
    assert "blueprint/auth/.links/D001.links.json" not in unit["uncommitted"]


def test_a_cited_unit_revised_but_not_committed_is_named_by_its_file(linked, cli):
    assert cli("unit", "revise", "auth", "--unit", "D001", stdin=UNIT | {"statement": "As [[D002]] says."})[0] == 0
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=LINK)[0] == 0
    commit(linked, "cite D002")
    revised(linked, "D002")
    assert stale(cli)["auth:D001"]["uncommitted"] == ["blueprint/auth/D002.json"]


def test_the_files_of_units_cited_in_other_records_are_named_also_when_their_record_is_gone(linked, cli):
    edit_record(linked, types=["system", "code"])
    for short_name in ("billing", "card", "pay"):
        cli("record", "create", "--under", "auth", stdin=AUTH | {"name": short_name, "short_name": short_name})
    for short_name in ("card", "pay"):
        cli("unit", "create", short_name, "--kind", "D", stdin=UNIT)
    cites = UNIT | {"statement": "As [[card:D001]] and [[pay:D001]] say."}
    cli("unit", "create", "billing", "--kind", "D", stdin=cites)
    assert cli("unit", "link", "billing", "--unit", "D001", stdin=LINK)[0] == 0
    commit(linked, "cite two records")
    assert cli("unit", "revise", "card", "--unit", "D001", stdin=UNIT | {"title": "Reworded"})[0] == 0
    shutil.rmtree(linked / "blueprint" / "auth" / "pay")
    revised(linked, "D001")  # of auth, which the unit does not cite
    named = ["blueprint/auth/card/D001.json", "blueprint/auth/pay/D001.json"]
    assert stale(cli)["billing:D001"]["uncommitted"] == named


def test_show_returns_the_units_linked_to_code_in_the_file_with_title_and_statement(linked, cli):
    code, reply = cli("links", "show", "src/login.py")
    assert (code, reply["status"], reply["file"]) == (0, "ok", "src/login.py")
    assert reply["units"] == [{"unit": "auth:D001", "title": UNIT["title"], "statement": UNIT["statement"]}]


def test_show_returns_units_of_every_record_a_systems_too_and_of_any_anchor_and_leaves_out_the_rest(repo, cli):
    git(repo, "init", "-q")
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    (repo / "a.py").write_text("x = 1\n")
    (repo / "b.py").write_text("y = 1\n")
    git(repo, "add", "-A")
    both = {"anchors": [{"file": file, "start": 1, "end": 1} for file in ("a.py", "b.py")]}
    for record in ("blueprint", "auth"):
        for unit in ("D001", "D002", "D003"):
            code, reply = cli("unit", "create", record, "--kind", "D", stdin=UNIT | {"title": f"{record} {unit}"})
            assert code == 0, reply
        for unit in ("D001", "D003"):
            assert cli("unit", "link", record, "--unit", unit, stdin=both)[0] == 0
    code, reply = cli("links", "show", "b.py")
    assert code == 0, reply
    assert [unit["unit"] for unit in reply["units"]] == ["auth:D001", "auth:D003", "blueprint:D001", "blueprint:D003"]


@pytest.mark.parametrize("file", ["src/login.py", "src/enter.py"])
def test_show_returns_a_unit_whichever_of_its_anchors_is_in_the_file(linked, cli, file):
    (linked / "src" / "enter.py").write_text("x = 1\n")
    git(linked, "add", "-A")
    two = {"anchors": [*LINK["anchors"], {"file": "src/enter.py", "start": 1, "end": 1}]}
    assert cli("unit", "link", "auth", "--unit", "D002", stdin=two)[0] == 0
    assert "auth:D002" in [unit["unit"] for unit in cli("links", "show", file)[1]["units"]]


@pytest.mark.parametrize("file", ["tests/test_login.py", "src/new.py"])
def test_show_finds_no_unit_for_a_file_that_holds_only_its_tests_or_that_none_names(linked, cli, file):
    code, reply = cli("links", "show", file)
    assert (code, reply["units"]) == (0, [])


@pytest.mark.parametrize(
    "file", ["/src/login.py", "./src/login.py", "src/../src/login.py", "src//login.py", "src\\login.py", ""]
)
def test_show_refuses_a_path_a_links_file_would_not_hold(linked, cli, file):
    code, reply = cli("links", "show", file)
    assert (code, reply["error"]) == (1, "invalid_input")


@pytest.mark.parametrize("args", [[], ["src/login.py", "src/other.py"]])
def test_show_takes_exactly_one_file(linked, cli, args):
    code, reply = cli("links", "show", *args)
    assert (code, reply["error"]) == (1, "invalid_input")


def test_show_stops_at_a_damaged_links_file_and_at_a_damaged_unit_of_the_file(linked, cli):
    unit_file(linked, "D002").write_text("{}")
    assert cli("links", "show", "src/login.py")[0] == 0
    unit_file(linked, "D001").write_text("{}")
    refused_as_damaged(cli("links", "show", "src/login.py"), "blueprint/auth/D001.json")
    write_links(linked, "D001", "{}")
    refused_as_damaged(cli("links", "show", "src/login.py"), "blueprint/auth/.links/D001.links.json")


def test_show_stops_at_a_damaged_links_file_of_any_record(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    write_links(linked, "D002", "{}")
    refused_as_damaged(cli("links", "show", "src/login.py"), "blueprint/auth/.links/D002.links.json")


def test_show_names_the_damaged_units_before_the_links_files(linked, cli):
    unit_file(linked, "D001").write_text("{}")
    write_links(linked, "D002", "{}")
    refused_as_damaged(
        cli("links", "show", "src/login.py"), "blueprint/auth/D001.json", "blueprint/auth/.links/D002.links.json"
    )
