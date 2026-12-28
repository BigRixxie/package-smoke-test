"""Builds sample Linux packages, good ones and ones with a deliberate defect.

Only the standard library is used, so they can be built on any system. An AppImage
needs Docker, because its content is a SquashFS image.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import subprocess
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA256 = "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
DESKTOP = "[Desktop Entry]\nType=Application\nName=Demo\nExec=demo %F\n"


def program(defect: str, data: str) -> str:
    text = (HERE / "demo.sh").read_text(encoding="utf-8")
    values = {
        "DATA": data,
        "VERSION": "9.9.9" if defect == "wrong-version" else "1.2.3",
        "HELP_CODE": "3" if defect == "bad-exit" else "0",
    }
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    return text


def _tar(files: dict[str, tuple[str, int]]) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as archive:
        directories = set()
        for name, (content, mode) in files.items():
            for parent in reversed(Path(name).parents):
                if parent.as_posix() not in directories | {"."}:
                    directories.add(parent.as_posix())
                    entry = tarfile.TarInfo(f"./{parent.as_posix()}")
                    entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                    archive.addfile(entry)
            data = content.encode()
            entry = tarfile.TarInfo(f"./{name}")
            entry.size, entry.mode = len(data), mode
            archive.addfile(entry, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), mtime=0)


def tar_gz(target: Path, defect: str = "good") -> Path:
    files = {"demo-1.2.3/bin/demo": (program(defect, "../share/header.txt"), 0o755)}
    if defect != "missing-file":
        files["demo-1.2.3/share/header.txt"] = ("header\n", 0o644)
    if defect == "missing-program":
        del files["demo-1.2.3/bin/demo"]
    target.write_bytes(_tar(files))
    return target


def deb(target: Path, defect: str = "good") -> Path:
    files = {
        "usr/bin/demo": (program(defect, "../share/pst-demo/header.txt"), 0o755),
        "usr/share/applications/demo.desktop": (
            DESKTOP.replace("demo %F", "absent") if defect == "bad-shortcut" else DESKTOP,
            0o644,
        ),
    }
    if defect != "missing-file":
        files["usr/share/pst-demo/header.txt"] = ("header\n", 0o644)
    if defect == "missing-program":
        del files["usr/bin/demo"]
    depends = "pst-does-not-exist" if defect == "bad-dependency" else "libc6, file"
    control = {
        "control": (
            "Package: pst-demo\nVersion: 1.2.3-1\nArchitecture: all\n"
            f"Maintainer: Nobody <nobody@example.invalid>\nDepends: {depends}\n"
            "Description: sample package of Package Smoke Test\n",
            0o644,
        )
    }
    if defect == "leftovers":
        script = "#!/bin/sh\nset -e\nmkdir -p /var/lib/pst-demo\ntouch /var/lib/pst-demo/cache\n"
        control["postinst"] = (script, 0o755)
    if defect == "broken-uninstaller":
        control["prerm"] = ("#!/bin/sh\necho 'prerm is broken' >&2\nexit 1\n", 0o755)
    if defect == "failing-install":
        control["postinst"] = ("#!/bin/sh\necho 'postinst is broken' >&2\nexit 7\n", 0o755)
    parts = (
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", _tar(control)),
        ("data.tar.gz", _tar(files)),
    )
    with target.open("wb") as file:
        file.write(b"!<arch>\n")
        for name, data in parts:
            file.write(f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n".encode())
            file.write(data + b"\n" * (len(data) % 2))
    return target


def appimage(target: Path, defect: str = "good") -> Path:
    with urllib.request.urlopen(RUNTIME, timeout=60) as response:
        runtime = response.read()
    assert hashlib.sha256(runtime).hexdigest() == RUNTIME_SHA256
    files = {
        "AppRun": (program(defect, "usr/share/header.txt"), 0o755),
        "demo.desktop": (DESKTOP, 0o644),
    }
    if defect != "missing-file":
        files["usr/share/header.txt"] = ("header\n", 0o644)
    script = (
        "apt-get -qq update && apt-get -qq install -y squashfs-tools; } >/dev/null 2>&1 && "
        "mkdir /d && tar -xz -C /d && mksquashfs /d /i -root-owned -quiet >/dev/null && cat /i"
    )
    image = subprocess.run(
        ["docker", "run", "--rm", "-i", "debian:13", "sh", "-c", "{ " + script],
        input=_tar(files), stdout=subprocess.PIPE, check=True, timeout=300,
    ).stdout  # fmt: skip
    target.write_bytes(runtime + image)
    return target
