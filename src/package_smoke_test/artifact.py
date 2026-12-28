"""Finds or downloads the package and checks that it is the expected file."""

from __future__ import annotations

import glob
import hashlib
import re
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from pathlib import Path
from typing import IO

from .config import Package, ReleaseAsset
from .errors import CheckFailed

MAX_DOWNLOAD = 4 * 1024**3
_MAGIC = {
    "msi": (b"\xd0\xcf\x11\xe0", "a Windows Installer database"),
    "nsis": (b"MZ", "a Windows program"),
    "inno": (b"MZ", "a Windows program"),
    "zip": (b"PK\x03\x04", "a ZIP archive"),
    "deb": (b"!<arch>\ndebian-binary", "a Debian package"),
    "tar.gz": (b"\x1f\x8b", "a gzip archive"),
    "appimage": (b"\x7fELF", "a Linux program"),
    "pkg": (b"xar!", "a macOS installer package"),
}


def find(package: Package, download_dir: Path) -> Path:
    if isinstance(package.artifact, ReleaseAsset):
        path = download_dir / package.artifact.asset
        _download(package.artifact, package.artifact.asset, path)
    else:
        # sorted() only for a stable message, more than one match is an error
        matches = sorted(p for p in glob.glob(str(package.artifact)) if Path(p).is_file())
        if not matches:
            raise CheckFailed(
                f"no file matches {package.artifact}. Was the package built or downloaded "
                "before this step?"
            )
        if len(matches) > 1:
            names = ", ".join(Path(p).name for p in matches)
            raise CheckFailed(f"{package.artifact} matches {len(matches)} files: {names}")
        path = Path(matches[0]).resolve()
    if path.stat().st_size == 0:
        raise CheckFailed(f"{path.name} is empty")
    return path


def check_type(package: Package, path: Path) -> None:
    if package.type not in _MAGIC:
        return
    magic, description = _MAGIC[package.type]
    with path.open("rb") as file:
        if file.read(len(magic)) != magic:
            raise CheckFailed(
                f"{path.name} is not {description}. The type '{package.type}' may be wrong, "
                "or the file is damaged"
            )


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        digest = hashlib.sha256()
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def expected_sha256(package: Package, name: str, download_dir: Path) -> list[str]:
    """Every checksum the maintainer gave for the file."""
    expected = [package.sha256] if package.sha256 else []
    if package.checksums is None:
        return expected
    if isinstance(package.artifact, ReleaseAsset):
        sums = download_dir / "checksums" / str(package.checksums)
        sums.parent.mkdir(exist_ok=True)
        _download(package.artifact, str(package.checksums), sums)
    else:
        sums = Path(package.checksums)
    try:
        lines = sums.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise CheckFailed(f"cannot read checksums from {sums}: {error}") from error
    found = []
    for line in lines:
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(?:.*/)?([^/]+?)\s*", line)
        if match and match[2] == name:
            found.append(match[1].lower())
    if not found:
        raise CheckFailed(f"{sums.name} has no SHA-256 checksum of {name}")
    return expected + found


class _GitHubOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str,
        headers: Message, newurl: str,
    ) -> urllib.request.Request | None:  # fmt: skip
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


def _check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (
        host == "github.com" or host.endswith(".githubusercontent.com")
    ):
        raise CheckFailed(
            f"download was redirected to {parts.scheme}://{host}, which is not GitHub"
        )


def _download(release: ReleaseAsset, name: str, target: Path) -> None:
    tag = urllib.parse.quote(release.tag, safe="")
    url = f"https://github.com/{release.repo}/releases/download/{tag}/{urllib.parse.quote(name)}"
    opener = urllib.request.build_opener(_GitHubOnly)
    size = 0
    try:
        with opener.open(url, timeout=60) as response, target.open("wb") as file:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise CheckFailed(f"{name} is larger than {MAX_DOWNLOAD} bytes")
                file.write(chunk)
            length = response.headers.get("Content-Length")
    except urllib.error.HTTPError as error:
        hint = ". Check repo, tag and asset; draft and private releases cannot be downloaded"
        raise CheckFailed(f"{url}: HTTP {error.code}{hint if error.code == 404 else ''}") from error
    except OSError as error:
        raise CheckFailed(f"{url}: {error}") from error
    if length and int(length) != size:
        raise CheckFailed(f"{url}: got {size} of {length} bytes")
