import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path

from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.verify.breaks import Break, Result
from blueprint.verify.scratch import Ran, Scratch, scratch
from blueprint.verify.settings import Settings

REFUSED = "No break was tried."
# No run starts later than this in a call, so that the last one still ends within the ten minutes that Claude Code
# gives a command at most. A setup and a test that both take all their time still leave room for the run without the
# break.
CALL_SECONDS = 420
SETUP_SECONDS = 240
TEST_SECONDS = 120


@dataclass(frozen=True)
class Trial:
    made: Scratch
    test: str
    end: float
    # What the tests of a break say with no break, asked once for each set of them.
    sound: dict[str, Ran] = field(default_factory=dict)

    def run(self, command: str, files: dict[str, bytes]) -> Ran | None:
        if time.monotonic() > self.end:
            return None
        self.made.fresh()
        self.made.write(files)
        return self.made.run(command, TEST_SECONDS)

    def of(self, files: dict[str, bytes], tests: list[str]) -> dict[str, object]:
        command = f"{self.test} {shlex.join(tests)}"
        ran = self.run(command, files)
        if ran is None:
            return {"result": Result.NOT_TRIED}
        if ran.passed:
            return {"result": Result.MISSED, "output": ran.output}
        sound = self.sound.get(command) or self.run(command, {})
        if sound is None:
            return {"result": Result.NOT_TRIED}
        self.sound[command] = sound
        if sound.passed:
            return {"result": Result.CAUGHT, "output": ran.output}
        return {"result": Result.FAILS_ANYWAY, "output": ran.output, "output_without": sound.output}


def tried(root: Path, settings: Settings, breaks: list[Break]) -> list[dict[str, object]]:
    end = time.monotonic() + CALL_SECONDS
    with scratch(root) as made:
        files = all_broken(made.root, breaks)
        set_up(made, settings.setup)
        trial = Trial(made, settings.test, end)
        return [{"name": one.name, **trial.of(files[one.name], one.tests)} for one in breaks]


def all_broken(copied: Path, breaks: list[Break]) -> dict[str, dict[str, bytes]]:
    # The files each break changes, as they are with it. Every fault is told at once, before anything runs.
    files, wrong = {}, []
    for one in breaks:
        try:
            files[one.name] = broken(copied, one)
        except ValueError as error:
            wrong.append(f"{one.name}: {error}")
    if wrong:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{REFUSED} {'; '.join(wrong)}.",
            "Put each right and send them all again. When old stands more than once, take in more of its line or the "
            "line next to it.",
        )
    return files


def broken(copied: Path, one: Break) -> dict[str, bytes]:
    texts: dict[str, str] = {}
    for edit in one.edits:
        file = str(Path(edit.file))
        path = copied / file
        # An absolute path, a .. and a symlink could each lead out of the copy, to the repository itself.
        if Path(file).is_absolute() or path.resolve() != copied / file or not path.is_file():
            msg = f"{edit.file} is no file of the repository that git does not ignore, by its path from the root"
            raise ValueError(msg)
        try:
            text = texts[file] if file in texts else path.read_bytes().decode()
        except UnicodeDecodeError:
            msg = f"{edit.file} is not UTF-8 text"
            raise ValueError(msg) from None
        if (count := text.count(edit.old)) != 1:
            msg = f"in {edit.file}, old stands {count} times and not once"
            raise ValueError(msg)
        texts[file] = text.replace(edit.old, edit.new)
    return {file: text.encode() for file, text in texts.items()}


def set_up(made: Scratch, setup: str | None) -> None:
    if setup is not None:
        ran = made.run(setup, SETUP_SECONDS)
        if not ran.passed:
            raise RefusalError(
                ErrorCode.ENVIRONMENT,
                f"{REFUSED} The setup command {setup!r} failed in the copy. {ran.output}",
                "Follow the tests by reading, and tell the user what failed. The copy has an empty home folder and "
                "none of the user's environment, so the command has to work on a machine that has only the programs.",
            )
    made.keep()
