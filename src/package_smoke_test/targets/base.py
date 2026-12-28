from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from pathlib import Path

from ..config import Package, SmokeTest
from ..errors import CheckFailed
from ..process import Completed


def glob_match(path: str, pattern: str, ignore_case: bool = False) -> bool:
    """`*` stays inside one directory, `**` does not. A match includes everything below it."""
    regex = ""
    for part in re.split(r"(\*\*|\*|\?)", pattern.replace("\\", "/").rstrip("/")):
        regex += {"**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return re.fullmatch(f"{regex}(/.*)?", path.replace("\\", "/"), flags) is not None


def topmost(paths: Iterable[str]) -> list[str]:
    """Drops paths which are inside another path of the list."""
    result: list[str] = []
    for path in sorted(paths, key=lambda p: p.replace("\\", "/") + "/"):
        if not result or not path.startswith((result[-1] + "/", result[-1] + "\\")):
            result.append(path)
    return result


def unexpected(paths: Iterable[str], keep: Iterable[str], ignore_case: bool = False) -> list[str]:
    """Paths which match no pattern. Directories around a kept file are expected as well."""
    patterns = list(keep)
    kept, other = set(), []
    for path in paths:
        if any(glob_match(path, pattern, ignore_case) for pattern in patterns):
            kept.update(_parents(path))
        else:
            other.append(path)
    return topmost(path for path in other if path not in kept)


def _parents(path: str) -> list[str]:
    return [path[: match.start()] for match in re.finditer(r"[\\/]", path)]


class Target(ABC):
    """A package in the environment where it is tested.

    The runner calls prepare, install, the checks, uninstall, leftovers and close, in
    this order. A method raises CheckFailed with an explanation if the package is wrong.
    """

    environment = ""

    def __init__(
        self, package: Package, artifact: Path, work: Path, log: Callable[[Completed], None]
    ):
        self.package = package
        self.artifact = artifact
        self.work = work
        self.log = log

    @abstractmethod
    def prepare(self) -> None:
        """Makes the environment ready. A failure is not the fault of the package."""

    @abstractmethod
    def install(self) -> str: ...

    @abstractmethod
    def find(self, path: str) -> str | None:
        """Full path of an installed file, or None. Relative paths start in the package."""

    @abstractmethod
    def which(self, command: str) -> str | None:
        """Full path of the command for a user who opens a new terminal."""

    @abstractmethod
    def check_shortcut(self, name: str) -> str: ...

    @abstractmethod
    def package_version(self) -> str | None:
        """Version known to the package manager of the system."""

    @abstractmethod
    def run_app(self, executable: str, test: SmokeTest, number: int) -> Completed:
        """Runs the installed program in a new directory which has the inputs of the test."""

    @abstractmethod
    def created_size(self, name: str, number: int) -> int | None:
        """Size of a file which test `number` made, or None."""

    def cannot_uninstall(self) -> str | None:
        """The reason why this type of package has no way to be uninstalled."""
        return None

    @abstractmethod
    def uninstall(self) -> str: ...

    @abstractmethod
    def leftovers(self) -> list[str]: ...

    def close(self) -> None:  # noqa: B027
        """Removes the environment. Runs also after a failure."""

    def check(self, result: Completed, action: str, hint: str = "") -> Completed:
        """Logs a finished step and fails if it did not succeed."""
        self.log(result)
        if result.timed_out:
            raise CheckFailed(
                f"{action} did not end in {self.package.timeout:g} seconds. "
                "It may wait for an answer to a dialog"
            )
        if result.exit_code != 0:
            raise CheckFailed(f"{action} returned exit code {exit_code_text(result)}{hint}")
        return result


def exit_code_text(result: Completed) -> str:
    code = result.exit_code
    known = {
        0xC0000135: "a DLL is missing",
        0xC000007B: "a DLL of a wrong architecture",
        0xC0000005: "crash, access violation",
        0xC0000409: "crash",
        126: "the program cannot be executed",
        127: "the program or one of its shared libraries is missing",
        134: "crash, abort",
        139: "crash, segmentation fault",
    }.get(code & 0xFFFFFFFF)
    number = f"0x{code & 0xFFFFFFFF:08X}" if code & 0xFFFFFFFF > 0xFFFF else str(code)
    return f"{number} ({known})" if known else number
