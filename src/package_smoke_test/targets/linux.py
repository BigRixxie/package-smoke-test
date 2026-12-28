"""Linux packages, always tested in a new container that is removed afterwards."""

from __future__ import annotations

import posixpath
import re
import secrets
import shlex
from collections.abc import Sequence
from pathlib import Path

from ..archive import check_tar
from ..config import SmokeTest
from ..errors import CheckFailed
from ..process import Completed, run
from .base import Target, glob_match, topmost, unexpected

USER = "12345"
HOME = "/home/pst"
APP = f"{HOME}/app"
TESTS = f"{HOME}/smoke"
UPLOAD = "/opt/package-smoke-test"
# The container ends by itself even if this program is killed.
LIFETIME = 4 * 3600

# Changed by apt and dpkg for every package, so they say nothing about this one.
_DPKG_NOISE = (
    "/var/cache/apt/**", "/var/cache/debconf/**", "/var/cache/ldconfig/**", "/var/cache/man/**",
    "/var/cache/fontconfig/**", "/var/lib/apt/**", "/var/lib/dpkg/**", "/var/log/**",
    "/etc/ld.so.cache*", "/usr/share/mime/**", "/usr/share/icons/*/icon-theme.cache",
    "/usr/share/applications/mimeinfo.cache", "/usr/share/glib-2.0/schemas/gschemas.compiled",
)  # fmt: skip


class LinuxTarget(Target):
    container = ""
    upload_name = "package"
    before: set[str]
    ignored: tuple[str, ...] = ()

    def docker(self, *args: str, timeout: float = 120) -> Completed:
        return run(["docker", *args], timeout=timeout)

    def prepare(self) -> None:
        image = self.package.image or ""
        self.environment = f"container {image}"
        name = f"package-smoke-test-{secrets.token_hex(8)}"
        started = self.docker(
            "run", "--detach", "--rm", "--init", "--name", name, "--label", "package-smoke-test",
            "--pids-limit", "4096", "--entrypoint", "sleep", image, str(LIFETIME),
            timeout=900,
        )  # fmt: skip
        self.container = name
        if started.timed_out or started.exit_code != 0:
            raise CheckFailed(
                f"cannot start a container of {image}. Docker with Linux containers is needed: "
                f"{started.output.strip()[-600:]}"
            )
        self.sh(
            f'echo "pst:x:{USER}:{USER}::{HOME}:/bin/sh" >> /etc/passwd && '
            f"echo 'pst:x:{USER}:' >> /etc/group && "
            f"mkdir -p {UPLOAD} {APP} {TESTS} && chown -R {USER}:{USER} {HOME}"
        )
        # a fixed name, so that nothing in the container depends on the name of the file
        self.upload(self.artifact, f"{UPLOAD}/{self.upload_name}")

    def exec(
        self, argv: Sequence[str], *, timeout: float = 60, user: str = "0", cwd: str = "/",
        env: dict[str, str] | None = None,
    ) -> Completed:  # fmt: skip
        variables = {"HOME": HOME if user != "0" else "/root", "LANG": "C.UTF-8", **(env or {})}
        options = [part for k, v in variables.items() for part in ("--env", f"{k}={v}")]
        result = self.docker(
            "exec", "--user", user, "--workdir", cwd, *options, self.container,
            "timeout", "-k", "5", f"{timeout:g}", *argv,
            timeout=timeout + 30,
        )  # fmt: skip
        ended = result.exit_code in (124, 137, 143) and result.seconds >= timeout
        return Completed(
            list(argv), result.exit_code, result.output, result.seconds, result.timed_out or ended
        )

    def sh(self, script: str, *args: str, user: str = "0") -> str:
        """A step of this program itself. Data is passed as arguments, never in the script."""
        result = self.exec(["sh", "-c", script, "sh", *args], user=user, timeout=300)
        if result.exit_code != 0 or result.timed_out:
            raise CheckFailed(f"cannot work in the container: {result.output.strip()[-600:]}")
        return result.output

    def test(self, script: str, *args: str) -> bool:
        return self.exec(["sh", "-c", script, "sh", *args], user=USER).exit_code == 0

    def upload(self, source: Path, target: str) -> None:
        copied = self.docker("cp", str(source), f"{self.container}:{target}", timeout=600)
        if copied.exit_code != 0:
            raise CheckFailed(f"cannot copy {source.name} to the container: {copied.output}")
        self.sh('chown 0:0 "$1" && chmod 644 "$1"', target)

    def snapshot(self) -> set[str]:
        listing = self.sh("find / -xdev -print0 2>/dev/null || true")
        skip = (UPLOAD, TESTS, "/proc", "/sys", "/dev")
        return {
            path for path in listing.split("\0")
            if path and not any(path == s or path.startswith(s + "/") for s in skip)
        }  # fmt: skip

    def remember_files(self) -> None:
        self.before = self.snapshot()

    def find(self, path: str) -> str | None:
        full = posixpath.join(self.base_dir(), path)
        if re.search(r"[*?]", full):
            matches = topmost(p for p in self.snapshot() if glob_match(p, full))
            if len(matches) > 1:
                raise CheckFailed(f"{path} matches {len(matches)} files: {', '.join(matches[:5])}")
            return matches[0] if matches else None
        return full if self.test('test -e "$1"', full) else None

    def base_dir(self) -> str:
        return APP

    def which(self, command: str) -> str | None:
        script = 'command -v -- "$1"'
        result = self.exec(["sh", "-c", script, "sh", command], user=USER)
        return result.output.strip() if result.exit_code == 0 else None

    def check_shortcut(self, name: str) -> str:
        path = self.find(name if "/" in name else f"/usr/share/applications/{name}")
        if path is None:
            raise CheckFailed(f"there is no shortcut {name}")
        command = re.search(r"^Exec\s*=\s*(.+)$", self.sh('cat -- "$1"', path), re.MULTILINE)
        try:
            program = shlex.split(command[1])[0] if command else ""
        except (ValueError, IndexError):
            program = ""
        if not program:
            raise CheckFailed(f"{path} has no usable Exec line")
        if self.which(program) is None:
            raise CheckFailed(f"{path} starts {program}, which is not installed")
        return f"{path} starts {program}"

    def package_version(self) -> str | None:
        return None

    def app_env(self) -> dict[str, str]:
        return {}

    def run_app(self, executable: str, test: SmokeTest, number: int) -> Completed:
        directory = f"{TESTS}/{number}"
        self.sh('mkdir "$1"', directory, user=USER)
        for source in test.inputs:
            self.upload(source, f"{directory}/{source.name}")
            self.sh('chown "$1" "$2"', f"{USER}:{USER}", f"{directory}/{source.name}")
        try:
            return self.exec(
                [executable, *test.args],
                timeout=test.stays_running or test.timeout,
                user=USER,
                cwd=directory,
                env={**self.app_env(), **test.env},
            )
        finally:
            # everything which the program left running belongs to this user
            self.exec(["sh", "-c", "kill -9 -1 2>/dev/null; true"], user=USER)

    def created_size(self, name: str, number: int) -> int | None:
        path = f"{TESTS}/{number}/{name}"
        result = self.exec(["sh", "-c", 'test -f "$1" && wc -c < "$1"', "sh", path], user=USER)
        return int(result.output) if result.exit_code == 0 else None

    def uninstall(self) -> str:
        self.sh('rm -rf -- "$1"', APP)
        return "the program directory was removed, this package has no uninstaller"

    def leftovers(self) -> list[str]:
        after = self.snapshot()
        ignored = (*self.ignored, *self.package.uninstall.keep)
        deleted = unexpected(self.before - after - {APP}, ignored)
        return unexpected(after - self.before, ignored) + [f"deleted: {path}" for path in deleted]

    def close(self) -> None:
        if self.container:
            self.docker("rm", "--force", self.container)


class TarGz(LinuxTarget):
    def install(self) -> str:
        check_tar(self.artifact)
        self.remember_files()
        command = ["tar", "-xzf", f"{UPLOAD}/{self.upload_name}", "-C", APP]
        self.check(self.exec(command, user=USER, timeout=self.package.timeout), "tar")
        return f"unpacked to {APP}"


class AppImage(LinuxTarget):
    """Containers have no FUSE, so the image unpacks itself instead of being mounted."""

    image = f"{APP}/package.AppImage"
    # made by the runtime only in this mode, a user with FUSE never gets it
    ignored = ("/tmp/appimage_extracted_*",)  # noqa: S108

    def install(self) -> str:
        self.remember_files()
        self.sh('cp "$1" "$2" && chmod +x "$2"', f"{UPLOAD}/{self.upload_name}", self.image,
                user=USER)  # fmt: skip
        command = [self.image, "--appimage-extract"]
        self.check(
            self.exec(command, user=USER, cwd=APP, timeout=self.package.timeout),
            "unpacking of the AppImage",
        )
        return "the AppImage was made executable and its content was unpacked for the file checks"

    def base_dir(self) -> str:
        return f"{APP}/squashfs-root"

    def find(self, path: str) -> str | None:
        return self.image if path == "" else super().find(path)

    def app_env(self) -> dict[str, str]:
        return {"APPIMAGE_EXTRACT_AND_RUN": "1"}


class Deb(LinuxTarget):
    ignored = _DPKG_NOISE
    upload_name = "package.deb"
    name = ""

    def apt(self, *args: str) -> Completed:
        env = {"DEBIAN_FRONTEND": "noninteractive"}
        return self.exec(["apt-get", "-q", "-y", *args], timeout=self.package.timeout, env=env)

    def control(self, field: str) -> str:
        path = f"{UPLOAD}/{self.upload_name}"
        result = self.exec(["dpkg-deb", "--field", path, field])
        if result.exit_code != 0:
            raise CheckFailed(f"dpkg cannot read the package: {result.output.strip()}")
        return result.output.strip()

    def install(self) -> str:
        self.name = self.control("Package")
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", self.name):
            raise CheckFailed(f"'{self.name}' is not a valid name of a Debian package")
        if self.exec(["dpkg-query", "--status", self.name]).exit_code == 0:
            raise CheckFailed(f"{self.name} is already installed in {self.package.image}")
        self.check(self.apt("update"), "apt-get update")
        # Dependencies come first, so their files are not mistaken for files of this package.
        depends = ", ".join(filter(None, (self.control("Pre-Depends"), self.control("Depends"))))
        if depends:
            self.check(
                self.apt("satisfy", "--no-install-recommends", "--", depends),
                "installation of dependencies",
                f". {self.package.image} may not have a package from Depends: {depends}",
            )
        self.remember_files()
        path = f"{UPLOAD}/{self.upload_name}"
        self.check(self.apt("install", "--no-install-recommends", path), "apt-get install")
        return f"installed {self.name} {self.package_version()}"

    def base_dir(self) -> str:
        return "/"

    def package_version(self) -> str | None:
        query = ["dpkg-query", "--show", "--showformat=${Version}", self.name]
        return self.exec(query).output.strip()

    def uninstall(self) -> str:
        self.check(self.apt("purge", self.name), "apt-get purge")
        if self.exec(["dpkg-query", "--status", self.name]).exit_code == 0:
            raise CheckFailed(f"{self.name} is still installed after apt-get purge")
        return f"removed {self.name} with apt-get purge"

    def leftovers(self) -> list[str]:
        # a package must not touch home directories, so data of the user stays there
        return [path for path in super().leftovers() if not path.startswith(f"{HOME}/")]
