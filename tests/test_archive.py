from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from package_smoke_test import archive
from package_smoke_test.errors import CheckFailed


def make_tar(path: Path, *entries: tuple[str, bytes, str]) -> Path:
    with tarfile.open(path, "w:gz") as file:
        for name, kind, link in entries:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, link
            file.addfile(info, io.BytesIO())
    return path


FILE, LINK, HARD = tarfile.REGTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE


def test_tar_with_links_inside_is_accepted(tmp_path: Path) -> None:
    archive.check_tar(
        make_tar(
            tmp_path / "a", ("./app/lib/x.so.1", FILE, ""), ("app/lib/x.so", LINK, "x.so.1"),
            ("app/bin/x", LINK, "../lib/x.so"), ("app/y", HARD, "./app/lib/x.so.1"),
        )
    )  # fmt: skip


@pytest.mark.parametrize(
    "entries",
    [
        [("../x", FILE, "")],
        [("/etc/x", FILE, "")],
        [("a/../../x", FILE, "")],
        [("a", LINK, "/etc")],
        [("a/b", LINK, "../../x")],
        [("a", HARD, "../x")],
        [("a", LINK, "b"), ("a/x", FILE, "")],
        [("a", tarfile.FIFOTYPE, "")],
        [("a", tarfile.CHRTYPE, "")],
        [],
    ],
)
def test_unsafe_tar(tmp_path: Path, entries: list) -> None:
    with pytest.raises(CheckFailed):
        archive.check_tar(make_tar(tmp_path / "a", *entries))


def test_damaged_tar(tmp_path: Path) -> None:
    path = make_tar(tmp_path / "a", ("x", FILE, ""))
    path.write_bytes(path.read_bytes()[:40])
    with pytest.raises(CheckFailed):
        archive.check_tar(path)


def make_zip(path: Path, *names: str) -> Path:
    with zipfile.ZipFile(path, "w") as file:
        for name in names:
            info = zipfile.ZipInfo("x")
            info.filename = name
            file.writestr(info, "data")
    return path


def test_zip(tmp_path: Path) -> None:
    archive.extract_zip(make_zip(tmp_path / "a", "app/x.txt", "app/empty/"), tmp_path / "out")
    assert (tmp_path / "out/app/x.txt").read_text() == "data"
    assert (tmp_path / "out/app/empty").is_dir()


@pytest.mark.parametrize(
    "names",
    [
        ["../x"], ["/x"], ["a/../../x"], ["C:/x"], ["..\\x"], ["a:stream"], ["nul.txt"],
        ["a. "], ["x", "X"], [],
    ],
)  # fmt: skip
def test_unsafe_zip(tmp_path: Path, names: list[str]) -> None:
    target = tmp_path / "out"
    target.mkdir()
    with pytest.raises(CheckFailed):
        archive.extract_zip(make_zip(tmp_path / "a", *names), target)
    assert not list(target.iterdir())


def test_zip_with_link(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "a", "w") as file:
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        file.writestr(info, "/etc/passwd")
    with pytest.raises(CheckFailed, match="symbolic link"):
        archive.extract_zip(tmp_path / "a", tmp_path / "out")


def test_limits(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(archive, "MAX_SIZE", 3)
    with pytest.raises(CheckFailed, match="too large"):
        archive.extract_zip(make_zip(tmp_path / "a", "x"), tmp_path / "out")
