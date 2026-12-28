"""Runs a program with a time limit and ends everything it started."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import CheckFailed

MAX_OUTPUT = 10 * 1024 * 1024


@dataclass(frozen=True)
class Completed:
    argv: list[str]
    exit_code: int
    output: str
    seconds: float
    timed_out: bool = False
    # processes were still running after the main one ended and had to be ended
    lingering: bool = False


def run(
    argv: Sequence[str] | str,
    *,
    timeout: float,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    settle: float = 0,
) -> Completed:
    """Runs argv without a shell; a str is a complete command line of Windows.

    After it ends, waits up to `settle` seconds for its children.
    Uninstallers of Windows copy themselves and return at once, so the exit of the
    first process does not mean that the work is done.
    """
    start = time.monotonic()
    program = argv.split('" ')[0].strip('"') if isinstance(argv, str) else argv[0]
    with tempfile.TemporaryFile() as output:
        group = _Group()
        try:
            process = group.start(argv, stdin=subprocess.DEVNULL, stdout=output,
                                  stderr=subprocess.STDOUT, cwd=cwd, env=env)  # fmt: skip
        except OSError as error:
            group.close()
            raise CheckFailed(_start_error(program, error)) from error
        try:
            timed_out = flooded = False
            while process.poll() is None:
                timed_out = time.monotonic() - start >= timeout
                flooded = os.fstat(output.fileno()).st_size > MAX_OUTPUT
                if timed_out or flooded:
                    break
                time.sleep(0.02)
            settle_end = min(time.monotonic() + settle, start + timeout)
            while not (timed_out or flooded) and group.active() and time.monotonic() < settle_end:
                time.sleep(0.1)
            lingering = not timed_out and group.active()
        finally:
            group.kill()
            process.wait(30)
            group.close()
        seconds = time.monotonic() - start
        output.seek(0)
        text = output.read(MAX_OUTPUT).decode("utf-8", errors="replace").replace("\r\n", "\n")
    if flooded:
        raise CheckFailed(f"{program} wrote more than {MAX_OUTPUT} bytes and was ended")
    shown = [argv] if isinstance(argv, str) else list(argv)
    return Completed(shown, process.returncode, text, seconds, timed_out, lingering)


def _start_error(program: str, error: OSError) -> str:
    if getattr(error, "winerror", None) == 740:
        return f"{program} needs administrator rights, run the test on an elevated runner"
    return f"cannot start {program}: {error.strerror or error}"


if sys.platform == "win32":
    from ._winjob import Job

    class _Group:
        def __init__(self) -> None:
            self.job = Job()

        def start(self, argv: Sequence[str] | str, **options: Any) -> subprocess.Popen[bytes]:
            # suspended, so that no child can start before the process is in the job
            process = subprocess.Popen(argv, creationflags=0x4 | 0x08000000, **options)
            try:
                self.job.add_and_resume(process)
            except OSError:
                process.kill()
                raise
            return process

        def active(self) -> bool:
            return self.job.active() > 0

        def kill(self) -> None:
            self.job.kill()

        def close(self) -> None:
            self.job.close()

else:

    class _Group:
        pid = 0

        def start(self, argv: Sequence[str] | str, **options: Any) -> subprocess.Popen[bytes]:
            process = subprocess.Popen(argv, start_new_session=True, **options)
            self.pid = process.pid
            return process

        def active(self) -> bool:
            try:
                os.killpg(self.pid, 0)
            except (ProcessLookupError, PermissionError):
                return False
            return True

        def kill(self) -> None:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(self.pid, signal.SIGKILL)

        def close(self) -> None:
            pass
