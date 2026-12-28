"""Shared by systems without disposable containers: the package is installed on this machine."""

from __future__ import annotations

import glob
import os
import shutil
from abc import abstractmethod
from collections.abc import Iterable
from pathlib import Path

from ..config import SmokeTest
from ..errors import CheckFailed
from ..process import Completed, run
from .base import Target, unexpected

MAX_SCAN = 500_000


def _is_junction(entry: os.DirEntry[str]) -> bool:
    # DirEntry.is_junction is new in Python 3.12
    tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    return tag == 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT


def scan(directory: str, deep: bool) -> set[str]:
    """Paths in the directory. Links are listed but not followed."""
    found: set[str] = set()
    pending = [directory]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    found.add(entry.path)
                    if deep and entry.is_dir(follow_symlinks=False) and not _is_junction(entry):
                        pending.append(entry.path)
        except OSError:
            continue  # it was removed meanwhile or belongs to the system
        if len(found) > MAX_SCAN:
            raise CheckFailed(f"{directory} has too many files to compare")
    return found


class LocalTarget(Target):
    ignore_case = False
    # directories which programs of the system create at any time
    noise: tuple[str, ...] = ()
    before: set[str]

    def __init__(self, *args: object) -> None:
        super().__init__(*args)  # type: ignore[arg-type]
        self.tests_dir = self.work / "tests"
        self.app_dir = self.work / "app"
        self.tests_dir.mkdir()

    @abstractmethod
    def app_env(self) -> dict[str, str]:
        """A new environment. Variables of the CI job, such as tokens, are not in it."""

    @abstractmethod
    def shallow_dirs(self) -> Iterable[str]:
        """Large shared directories: only new entries directly in them are noticed."""

    def deep_dirs(self) -> list[str]:
        return [self.expand(path) for path in self.package.watch]

    def remember_files(self) -> None:
        # The shared directories belong to the system, even if this installer was the
        # first to need one, such as AppData\\Local\\Programs.
        self.before = self.snapshot() | set(self.shallow_dirs())

    def snapshot(self) -> set[str]:
        found: set[str] = set()
        for path in self.shallow_dirs():
            found |= scan(path, deep=False)
        for path in self.deep_dirs():
            found |= scan(path, deep=True)
        return found

    def expand(self, path: str) -> str:
        return os.path.normpath(os.path.expanduser(os.path.expandvars(path)))

    def base_dir(self) -> str:
        return str(self.app_dir)

    def find(self, path: str) -> str | None:
        expanded = self.expand(path)
        full = expanded if os.path.isabs(expanded) else os.path.join(self.base_dir(), expanded)
        if not glob.has_magic(full):
            return full if os.path.exists(full) else None
        matches = glob.glob(full)
        if len(matches) > 1:
            raise CheckFailed(f"{path} matches {len(matches)} files: {', '.join(matches[:5])}")
        return matches[0] if matches else None

    def which(self, command: str) -> str | None:
        return shutil.which(command, path=self.app_env()["PATH"])

    def package_version(self) -> str | None:
        return None

    def execute(self, argv: list[str] | str, settle: float = 0) -> Completed:
        return run(argv, timeout=self.package.timeout, env=self.app_env(), cwd=self.work,
                   settle=settle)  # fmt: skip

    def run_app(self, executable: str, test: SmokeTest, number: int) -> Completed:
        directory = self.tests_dir / str(number)
        directory.mkdir()
        for source in test.inputs:
            shutil.copy(source, directory / source.name)
        return run(
            [executable, *test.args],
            timeout=test.stays_running or test.timeout,
            cwd=directory,
            env={**self.app_env(), **test.env},
        )

    def created_size(self, name: str, number: int) -> int | None:
        path = self.tests_dir / str(number) / name
        return path.stat().st_size if path.is_file() else None

    def remove_own_dir(self, path: Path) -> None:
        """Only for a directory which this program made itself."""
        try:
            shutil.rmtree(path)
        except OSError as error:
            raise CheckFailed(f"cannot remove {error.filename}: {error.strerror}") from error

    def leftovers(self) -> list[str]:
        new = self.snapshot() - self.before
        for path in list(new):
            if os.path.isdir(path) and not os.path.islink(path):
                new |= scan(path, deep=True)
        keep = [self.expand(pattern) for pattern in (*self.noise, *self.package.uninstall.keep)]
        return unexpected(new, keep, self.ignore_case)
