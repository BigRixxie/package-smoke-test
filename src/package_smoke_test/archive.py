"""Checks archives before anything is unpacked: names in them are untrusted."""

from __future__ import annotations

import posixpath
import re
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path

from .errors import CheckFailed

MAX_FILES = 200_000
MAX_SIZE = 20 * 1024**3
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


def _safe_name(name: str, windows: bool) -> str:
    """Returns the normal form of the name, or fails if it can leave the directory."""
    bad = name.startswith("/") or ".." in name.split("/") or "\0" in name
    if windows:
        parts = [part for part in name.split("/") if part not in ("", ".")]
        # a colon is a drive or an alternate data stream
        bad = bad or bool(re.search(r'[\\:<>"|?*\x00-\x1f]', name))
        bad = bad or any(_RESERVED.fullmatch(p) or p != p.rstrip(". ") for p in parts)
    if bad:
        raise CheckFailed(f"unsafe path in the archive: {name!r}")
    return posixpath.normpath(name)


def _check_size(count: int, size: int) -> None:
    if count > MAX_FILES or size > MAX_SIZE:
        raise CheckFailed(f"the archive is too large to unpack: {count} files, {size} bytes")


def check_tar(path: Path) -> None:
    links: set[str] = set()
    count = size = 0
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                count += 1
                size += member.size
                _check_size(count, size)
                name = _safe_name(member.name, windows=False)
                parents = name.split("/")
                for depth in range(1, len(parents)):
                    if "/".join(parents[:depth]) in links:
                        raise CheckFailed(f"the archive writes through a link: {member.name!r}")
                if member.issym() or member.islnk():
                    start = posixpath.dirname(name) if member.issym() else ""
                    target = posixpath.normpath(posixpath.join(start, member.linkname))
                    if target.startswith("/") or target.split("/")[0] == "..":
                        raise CheckFailed(
                            f"link leaves the archive: {member.name!r} -> {member.linkname!r}"
                        )
                    if member.issym():
                        links.add(name)
                elif not (member.isfile() or member.isdir()):
                    raise CheckFailed(f"the archive has a device or a pipe: {member.name!r}")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise CheckFailed(f"{path.name} is damaged: {error}") from error
    if not count:
        raise CheckFailed(f"{path.name} has no files")


def extract_zip(path: Path, target: Path) -> None:
    """Unpacks into a new, empty directory."""
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            _check_size(len(members), sum(m.file_size for m in members))
            if not members:
                raise CheckFailed(f"{path.name} has no files")
            seen: set[str] = set()
            for member in members:
                name = _safe_name(member.filename, windows=True)
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise CheckFailed(f"the archive has a symbolic link: {member.filename!r}")
                if not member.is_dir():
                    if name.lower() in seen:
                        raise CheckFailed(f"the archive has two files named {name!r}")
                    seen.add(name.lower())
            for member in members:
                output = target / member.filename
                if member.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue
                output.parent.mkdir(parents=True, exist_ok=True)
                # zipfile never reads more than file_size, so the limit above holds
                with archive.open(member) as source, output.open("xb") as file:
                    shutil.copyfileobj(source, file, 1024 * 1024)
    except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, RuntimeError) as error:
        raise CheckFailed(f"{path.name} cannot be unpacked: {error}") from error
