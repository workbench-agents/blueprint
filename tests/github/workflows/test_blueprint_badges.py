from pathlib import Path

ROOT = Path(__file__).parents[3]
OWN = ROOT / ".github" / "workflows" / "blueprint-badges.yml"
SHIPPED = ROOT / "plugin" / "cli" / "blueprint" / "badge" / "workflow.yml"


def without_the_command(text: str) -> tuple[str, str]:
    # The lines up to the one that defines the command are where the two differ.
    before, _, rest = text.partition("        run: |\n")
    lines = rest.splitlines(keepends=True)
    defined = next(at for at, line in enumerate(lines) if line.lstrip().startswith("blueprint() {"))
    return before, "".join(lines[defined + 1 :])


def test_blueprints_own_workflow_is_the_one_it_ships_but_for_the_cli_it_runs():
    _, _, shipped = SHIPPED.read_text(encoding="utf-8").replace("@branch@", "main").partition("\n")
    assert without_the_command(OWN.read_text(encoding="utf-8")) == without_the_command(shipped)
