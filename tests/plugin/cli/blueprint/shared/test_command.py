from blueprint.shared.command import Command


def test_a_command_is_spelled_with_the_program_its_noun_and_its_verb():
    command = Command("record", "show", "Shows a record.", lambda args: {})
    assert command.spelling == "blueprint record show"
