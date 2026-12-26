import pytest

from tests.plugin.cli.blueprint.support import AUTH, UNIT, add_unit, edit_record, unit_file


@pytest.fixture
def sized(repo, cli):
    def with_top_level(count: int) -> None:
        cli("tree", "init", stdin=AUTH)
        edit_record(repo, next_number={"D": count + 1, "C": 1, "R": 1})
        for number in range(1, count + 1):
            add_unit(repo, f"D{number:03}")
        # A unit under another is not counted, however many there are.
        code, reply = cli("unit", "create", "auth", "--kind", "R", stdin=UNIT | {"of": "D001"})
        assert code == 0, reply

    return with_top_level


def test_a_record_at_the_signal_is_not_over_it_and_gets_no_hint(sized, cli):
    sized(20)
    code, reply = cli("record", "show", "auth")
    assert (code, reply["status"]) == (0, "ok")
    assert reply["size"] == {"top_level_units": 20, "signal": 20, "over_signal": False}


@pytest.mark.parametrize("shape", ["json", "text"])
def test_a_record_over_the_signal_says_so_with_a_hint_that_names_the_rule(sized, cli, shape):
    sized(21)
    code, reply = cli("record", "show", "auth", "--format", shape)
    assert (code, reply["status"]) == (0, "ok")
    hint = reply["size"].pop("hint")
    assert reply["size"] == {"top_level_units": 21, "signal": 20, "over_signal": True}
    assert "blueprint:D029, https://" in hint
    assert "`record validate` does not report it" in hint


def test_a_record_over_the_signal_still_validates_and_still_takes_a_unit(sized, cli):
    sized(21)
    code, reply = cli("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    assert code == 0, reply
    _, shown = cli("record", "show", "auth")
    assert shown["size"]["top_level_units"] == 22
    _, checked = cli("record", "validate", "auth")
    assert (checked["valid"], checked["issues"]) == (True, [])


def test_a_faulty_unit_is_not_counted_and_unit_leaves_the_size_out(sized, repo, cli):
    sized(21)
    unit_file(repo, "D021").write_text("{}")
    _, reply = cli("record", "show", "auth")
    assert reply["status"] == "partial"
    assert reply["size"] == {"top_level_units": 20, "signal": 20, "over_signal": False}
    _, reply = cli("record", "show", "auth", "--unit", "D001")
    assert "size" not in reply


def test_a_unit_whose_of_names_no_unit_is_not_counted(sized, repo, cli):
    # Only a hand edit makes one; the text shows it at the top, but the rule counts the units without of.
    sized(20)
    add_unit(repo, "D020", of="D099")
    _, reply = cli("record", "show", "auth")
    assert reply["size"]["top_level_units"] == 19
