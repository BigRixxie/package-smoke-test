"""Runs every check of a package in order and records what happened."""

from __future__ import annotations

import re
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache, partial
from pathlib import Path

from . import artifact, process
from .config import Package, SmokeTest
from .errors import CheckFailed
from .process import Completed
from .targets import TARGETS
from .targets.base import Target, exit_code_text

PASSED, FAILED, SKIPPED = "passed", "failed", "skipped"
MAX_LISTED = 20


@dataclass
class Check:
    name: str
    status: str
    message: str
    seconds: float = 0
    output: str = ""
    log: str | None = None


@dataclass
class PackageResult:
    name: str
    type: str
    required: bool
    status: str = PASSED
    environment: str = ""
    file: str = ""
    sha256: str = ""
    checks: list[Check] = field(default_factory=list)


def current_system() -> str:
    return {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")


def missing_here(package: Package) -> str | None:
    """What this machine lacks to test the package, or None."""
    system = current_system()
    if package.system == system:
        return None
    if package.system == "Linux" and _has_linux_containers():
        return None
    needed = "Linux, or Docker with Linux containers" if package.system == "Linux" else ""
    return f"needs {needed or package.system}, this is {system}"


@cache
def _has_linux_containers() -> bool:
    # Docker on Windows runners of GitHub has only Windows containers
    try:
        done = process.run(["docker", "info", "--format", "{{.OSType}}"], timeout=30)
    except CheckFailed:
        return False
    return done.exit_code == 0 and done.output.strip().endswith("linux")


def skip(package: Package, reason: str) -> PackageResult:
    check = Check("package", SKIPPED, reason)
    return PackageResult(package.name, package.type, package.required, SKIPPED, checks=[check])


def test_package(package: Package, logs: Path, report: Callable[[Check], None]) -> PackageResult:
    return _Run(package, logs, report).run()


class _Run:
    def __init__(self, package: Package, logs: Path, report: Callable[[Check], None]):
        self.package = package
        self.logs = logs / package.name
        self.report = report
        self.result = PackageResult(package.name, package.type, package.required)
        self.outputs: list[Completed] = []
        self.blocked_by: str | None = None

    def step(self, name: str, action: Callable[[], str], *, gate: bool = False) -> bool:
        """Runs one check. When a gate fails, the checks which depend on it are skipped."""
        if self.blocked_by:
            self.add(Check(name, SKIPPED, f"not run, because '{self.blocked_by}' failed"))
            return False
        self.outputs = []
        start = time.monotonic()
        try:
            status, message = PASSED, action()
        except CheckFailed as error:
            status, message = FAILED, str(error)
        except Exception as error:
            # a bug or a full disk must fail this package, not hide the results of others
            traceback.print_exc()
            status, message = FAILED, f"unexpected {type(error).__name__}: {error}"
        check = Check(name, status, message, round(time.monotonic() - start, 2))
        self.save_log(check)
        self.add(check)
        if status == FAILED and gate:
            self.blocked_by = name
        return status == PASSED

    def add(self, check: Check) -> None:
        self.result.checks.append(check)
        self.report(check)

    def save_log(self, check: Check) -> None:
        if not self.outputs:
            return
        parts = [
            f"$ {' '.join(done.argv)}\n{done.output.rstrip()}\n"
            f"[exit code {done.exit_code}, {done.seconds:.1f} s"
            f"{', time limit reached' if done.timed_out else ''}]\n"
            for done in self.outputs
        ]
        self.logs.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^A-Za-z0-9]+", "-", check.name).strip("-")[:60]
        file = self.logs / f"{len(self.result.checks) + 1:02}-{slug}.log"
        file.write_text("\n".join(parts), encoding="utf-8", newline="\n")
        check.log = f"{self.logs.parent.name}/{self.logs.name}/{file.name}"
        check.output = self.outputs[-1].output[-4000:]

    def run(self) -> PackageResult:
        with tempfile.TemporaryDirectory(
            prefix="package-smoke-test-", ignore_cleanup_errors=True
        ) as temp:
            work = Path(temp)
            target: Target | None = None
            try:
                if self.step("artifact", lambda: self.artifact(work), gate=True):
                    target = TARGETS[self.package.type](
                        self.package, self.file, work, lambda done: self.outputs.append(done)
                    )
                self.test(target)
            finally:
                if target:
                    self.result.environment = target.environment
                    target.close()
        if any(check.status == FAILED for check in self.result.checks):
            self.result.status = FAILED
        return self.result

    def artifact(self, work: Path) -> str:
        downloads = work / "download"
        downloads.mkdir()
        self.file = artifact.find(self.package, downloads)
        actual = artifact.sha256(self.file)
        self.result.file, self.result.sha256 = self.file.name, actual
        expected = artifact.expected_sha256(self.package, self.file.name, downloads)
        for value in expected:
            if value != actual:
                raise CheckFailed(f"SHA-256 of {self.file.name} is {actual}, expected {value}")
        artifact.check_type(self.package, self.file)
        verified = "matches" if expected else "not compared, no checksum was given"
        return f"{self.file.name}, SHA-256 {actual[:12]}… {verified}"

    def test(self, target: Target | None) -> None:
        package = self.package
        # target is None only when the first gate failed, and then no action runs
        t: Target = target  # type: ignore[assignment]

        def prepare() -> str:
            t.prepare()
            return t.environment

        self.step("environment", prepare, gate=True)
        self.step("install", lambda: t.install(), gate=True)
        installed = self.blocked_by is None

        if package.package_version:
            self.step("package version", partial(self.package_version, t))
        for path in package.files:
            self.step(f"file {path}", partial(self.file_exists, t, path))
        for command in package.on_path:
            self.step(f"command {command}", partial(self.command, t, command))
        for name in package.shortcuts:
            self.step(f"shortcut {name}", partial(t.check_shortcut, name) if t else str)

        self.step("executable", partial(self.executable, t), gate=True)
        if package.expected_version:
            self.step("version", partial(self.version, t))
        for number, test in enumerate(package.tests, 1):
            self.step(f"test {test.name}", partial(self.smoke, t, test, number))

        # a missing program does not stop the test of the uninstaller
        if installed:
            self.blocked_by = None
        self.uninstall(t, installed)

    def uninstall(self, target: Target, installed: bool) -> None:
        reason = None if self.package.uninstall.enabled else "turned off in the configuration"
        if installed:
            reason = reason or target.cannot_uninstall()
        if reason:
            self.add(Check("uninstall", SKIPPED, reason))
            return
        self.step("uninstall", lambda: target.uninstall())
        # runs also after a failed uninstaller: the list of files shows what it did not do
        self.step("leftover files", lambda: self.leftovers(target))

    def package_version(self, target: Target) -> str:
        actual, expected = target.package_version(), self.package.package_version
        if actual != expected:
            raise CheckFailed(f"the package has version {actual or 'unknown'}, expected {expected}")
        return f"{actual}"

    def file_exists(self, target: Target, path: str) -> str:
        full = target.find(path)
        if full is None:
            raise CheckFailed(f"{path} was not installed")
        return full

    def command(self, target: Target, name: str) -> str:
        full = target.which(name)
        if full is None:
            raise CheckFailed(f"'{name}' is not found on PATH of a new terminal")
        return full

    def resolve(self, target: Target, executable: str) -> str:
        if self.package.type == "deb" and "/" not in executable:
            return self.command(target, executable)
        return self.file_exists(target, executable)

    def executable(self, target: Target) -> str:
        self.program = self.resolve(target, self.package.executable or "")
        return self.program

    def version(self, target: Target) -> str:
        expected = self.package.expected_version or ""
        test = SmokeTest("version", self.package.version_args)
        done = target.run_app(self.program, test, 0)
        self.outputs.append(done)
        self.finished(done, test)
        # 1.2 must not match 11.2, 1.2.3 or 1.2-beta
        pattern = rf"(?<![\w.])v?{re.escape(expected)}(?![\w.+~-]*\w)"
        if not re.search(pattern, done.output):
            first = next((x.strip() for x in done.output.splitlines() if x.strip()), "nothing")
            raise CheckFailed(f"the program does not report version {expected}. It says: {first}")
        return f"the program reports {expected}"

    def finished(self, done: Completed, test: SmokeTest) -> None:
        if done.timed_out:
            raise CheckFailed(f"the program did not end in {test.timeout:g} seconds")
        if done.exit_code != test.exit_code:
            raise CheckFailed(f"exit code is {exit_code_text(done)}, expected {test.exit_code}")

    def smoke(self, target: Target, test: SmokeTest, number: int) -> str:
        for source in test.inputs:
            if not source.is_file():
                raise CheckFailed(f"the input file {source} does not exist")
        program = self.resolve(target, test.executable) if test.executable else self.program
        done = target.run_app(program, test, number)
        self.outputs.append(done)
        if test.stays_running is None:
            self.finished(done, test)
        elif not done.timed_out:
            raise CheckFailed(
                f"the program ended after {done.seconds:.1f} seconds with exit code "
                f"{exit_code_text(done)}, expected it to run for {test.stays_running:g} seconds"
            )
        for text in test.output_contains:
            if text not in done.output:
                raise CheckFailed(f"the output does not have the text '{text}'")
        if test.output_matches and not re.search(test.output_matches, done.output, re.MULTILINE):
            raise CheckFailed(f"the output does not match {test.output_matches}")
        for name in test.creates:
            size = target.created_size(name, number)
            if not size:
                problem = "was not created" if size is None else "is empty"
                raise CheckFailed(f"the file {name} {problem}")
        if test.stays_running is not None:
            return f"still running after {test.stays_running:g} seconds"
        created = f", created {', '.join(test.creates)}" if test.creates else ""
        return f"exit code {done.exit_code}{created}"

    def leftovers(self, target: Target) -> str:
        found = target.leftovers()
        if found:
            shown = "\n".join(found[:MAX_LISTED])
            more = f"\nand {len(found) - MAX_LISTED} more" if len(found) > MAX_LISTED else ""
            raise CheckFailed(
                f"{len(found)} unexpected after uninstallation. "
                f"If this is data of the user, add it to uninstall.keep:\n{shown}{more}"
            )
        return "nothing unexpected is left"
