"""macOS packages. They are installed on this machine, which must be disposable."""

from __future__ import annotations

import os
import platform
import subprocess
from collections.abc import Iterable
from pathlib import Path

from ..errors import CheckFailed
from .base import unexpected
from .local import LocalTarget

_PATH = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


class MacTarget(LocalTarget):
    def prepare(self) -> None:
        self.environment = f"macOS {platform.mac_ver()[0]} {platform.machine()}, this machine"
        self.before = self.snapshot()

    def shallow_dirs(self) -> Iterable[str]:
        library = ("Application Support", "Caches", "LaunchAgents", "LaunchDaemons", "Preferences")
        yield from (str(Path.home()), "/Applications", "/usr/local", "/usr/local/bin", "/opt")
        for name in library:
            yield str(Path.home() / "Library" / name)
            yield f"/Library/{name}"

    def app_env(self) -> dict[str, str]:
        names = ("HOME", "USER", "LOGNAME", "TMPDIR", "SHELL")
        env = {name: os.environ[name] for name in names if name in os.environ}
        return {**env, "PATH": _PATH, "LANG": "en_US.UTF-8"}

    def check_shortcut(self, name: str) -> str:
        raise CheckFailed("shortcuts are not available on macOS")


class Dmg(MacTarget):
    """A disk image with an application which the user drags to a directory."""

    installed: Path | None = None

    def base_dir(self) -> str:
        return self.expand(self.package.install_dir or "/Applications")

    def install(self) -> str:
        mount = self.work / "volume"
        mount.mkdir()
        self.check(
            self.execute(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen",
                          "-mountpoint", str(mount), str(self.artifact)]),
            "hdiutil attach",
        )  # fmt: skip
        try:
            apps = [p for p in mount.glob("*.app") if p.is_dir() and not p.is_symlink()]
            if len(apps) != 1:
                raise CheckFailed(f"expected one application in the disk image, found {len(apps)}")
            target = Path(self.base_dir()) / apps[0].name
            if os.path.lexists(target):
                raise CheckFailed(f"{target} exists before the installation, use a clean machine")
            self.installed = target
            self.check(self.execute(["ditto", str(apps[0]), str(target)]), "copying")
        finally:
            self.log(self.execute(["hdiutil", "detach", "-force", str(mount)]))
        return f"copied {target.name} to {target.parent}"

    def package_version(self) -> str | None:
        plist = f"{self.installed}/Contents/Info.plist"
        key = "CFBundleShortVersionString"
        result = self.execute(["plutil", "-extract", key, "raw", "-o", "-", plist])
        return result.output.strip() if result.exit_code == 0 else None

    def uninstall(self) -> str:
        if self.installed is None:
            raise CheckFailed("nothing was installed")
        self.remove_own_dir(self.installed)
        return "the application was removed, a disk image has no uninstaller"


class Pkg(MacTarget):
    receipts: list[str]
    installed_files: set[str]

    def _receipts(self) -> set[str]:
        return set(self.execute(["pkgutil", "--pkgs"]).output.split())

    def base_dir(self) -> str:
        return "/"

    def install(self) -> str:
        before = self._receipts()
        command = ["sudo", "-n", "installer", "-pkg", str(self.artifact), "-target", "/"]
        self.check(self.execute(command, settle=10), "the installer")
        self.receipts = sorted(self._receipts() - before)
        if not self.receipts:
            raise CheckFailed("the installer registered no new package, use a clean machine")
        return f"installed {', '.join(self.receipts)}"

    def package_version(self) -> str | None:
        info = self.execute(["pkgutil", "--pkg-info", self.receipts[0]]).output
        lines = dict(line.split(": ", 1) for line in info.splitlines() if ": " in line)
        return lines.get("version")

    def cannot_uninstall(self) -> str | None:
        if self.package.uninstall.command:
            return None
        return "macOS cannot uninstall a PKG. Set uninstall.command if the project has a script"

    def files(self) -> set[str]:
        found = set()
        for receipt in self.receipts:
            listing = self.execute(["pkgutil", "--only-files", "--files", receipt])
            info = self.execute(["pkgutil", "--pkg-info", receipt]).output
            location = next((x[10:] for x in info.splitlines() if x.startswith("location: ")), "")
            found |= {os.path.join("/", location, x) for x in listing.output.splitlines() if x}
        return found

    def uninstall(self) -> str:
        self.installed_files = self.files()
        command = [self.expand(self.package.uninstall.command[0]),
                   *self.package.uninstall.command[1:]]  # fmt: skip
        self.check(self.execute(command, settle=self.package.timeout), "the uninstaller")
        return f"finished: {subprocess.list2cmdline(command)}"

    def leftovers(self) -> list[str]:
        remaining = {path for path in self.installed_files if os.path.lexists(path)}
        keep = [self.expand(pattern) for pattern in self.package.uninstall.keep]
        found = super().leftovers()
        extra = unexpected(remaining, keep)
        return found + [p for p in extra if not any(p.startswith((f, f"{f}/")) for f in found)]
