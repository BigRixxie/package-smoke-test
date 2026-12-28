"""Builds sample macOS packages with tools which are a part of macOS."""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path

from .linux import program


def app(directory: Path, defect: str) -> Path:
    contents = directory / "PST Demo.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    executable = contents / "MacOS" / "demo"
    executable.write_text(program(defect, "../Resources/header.txt"))
    executable.chmod(0o755)
    if defect != "missing-file":
        (contents / "Resources" / "header.txt").write_text("header\n")
    info = {
        "CFBundleIdentifier": "invalid.example.pst-demo",
        "CFBundleExecutable": "demo",
        "CFBundleName": "PST Demo",
        "CFBundleShortVersionString": "1.2.3",
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    return contents.parent


def dmg(target: Path, defect: str) -> None:
    source = target.parent / "volume-source"
    app(source, defect)
    (source / "Applications").symlink_to("/Applications")
    subprocess.run(["hdiutil", "create", "-quiet", "-volname", "PST Demo", "-srcfolder",
                    str(source), "-format", "UDZO", str(target)], check=True)  # fmt: skip


def pkg(target: Path, defect: str) -> None:
    source = target.parent / "pkg-source"
    app(source, defect)
    subprocess.run(["pkgbuild", "--quiet", "--root", str(source), "--identifier",
                    "invalid.example.pst-demo", "--version", "1.2.3", "--install-location",
                    "/Applications", str(target)], check=True)  # fmt: skip
