import re

from blueprint.cli.index import COMMANDS


def test_every_command_is_a_noun_and_a_verb():
    assert all(re.fullmatch(r"blueprint [a-z]+ [a-z]+", command.spelling) for command in COMMANDS.values())


def test_only_the_stale_check_has_the_word_check_in_its_name():
    assert [command.spelling for command in COMMANDS.values() if "check" in command.spelling] == [
        "blueprint links check"
    ]
