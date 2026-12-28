"""Real packages in real containers: every deliberate defect must be found, and only it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fixtures import linux
from helpers import COMMON, failed, run

pytestmark = pytest.mark.linux_e2e

DEB = {
    **COMMON,
    "type": "deb",
    "artifact": "demo.deb",
    "image": "debian:13",
    "executable": "demo",
    "package_version": "1.2.3-1",
    "files": ["/usr/share/pst-demo/header.txt"],
    "shortcuts": ["demo.desktop"],
}
TAR = {
    **COMMON,
    "type": "tar.gz",
    "artifact": "demo.tar.gz",
    "image": "debian:13",
    "executable": "demo-*/bin/demo",
    "files": ["demo-1.2.3/share/header.txt"],
}
APPIMAGE = {
    **COMMON,
    "type": "appimage",
    "artifact": "demo.AppImage",
    "image": "debian:13",
    "files": ["usr/share/header.txt"],
}


@pytest.mark.parametrize(
    ("defect", "expected"),
    [
        ("good", set()),
        ("missing-file", {"file /usr/share/pst-demo/header.txt", "test convert"}),
        ("missing-program", {"executable", "shortcut demo.desktop"}),
        ("bad-exit", {"test help"}),
        ("wrong-version", {"version"}),
        ("bad-shortcut", {"shortcut demo.desktop"}),
        ("bad-dependency", {"install"}),
        ("failing-install", {"install"}),
        ("broken-uninstaller", {"uninstall", "leftover files"}),
        ("leftovers", {"leftover files"}),
    ],
)
def test_deb(tmp_path: Path, defect: str, expected: set[str]) -> None:
    linux.deb(tmp_path / "demo.deb", defect)
    code, checks, _ = run(tmp_path, DEB)
    assert failed(checks) == expected
    assert code == (1 if expected else 0)
    if defect == "good":
        assert {check["status"] for check in checks.values()} == {"passed"}
    if defect == "leftovers":
        assert "/var/lib/pst-demo" in checks["leftover files"]["message"]
    if defect == "failing-install":
        assert "postinst is broken" in checks["install"]["output"]
        log = tmp_path / "report" / checks["install"]["log"]
        assert "postinst is broken" in log.read_text(encoding="utf-8")
    if defect == "bad-dependency":
        assert "pst-does-not-exist" in checks["install"]["message"]
        assert checks["version"]["status"] == "skipped"
        assert checks["uninstall"]["status"] == "skipped"


@pytest.mark.parametrize(
    ("defect", "expected"),
    [
        ("good", set()),
        ("missing-file", {"file demo-1.2.3/share/header.txt", "test convert"}),
        ("missing-program", {"executable"}),
        ("bad-exit", {"test help"}),
        ("wrong-version", {"version"}),
    ],
)
def test_tar(tmp_path: Path, defect: str, expected: set[str]) -> None:
    linux.tar_gz(tmp_path / "demo.tar.gz", defect)
    code, checks, _ = run(tmp_path, TAR)
    assert failed(checks) == expected
    assert code == (1 if expected else 0)


@pytest.mark.parametrize(
    ("defect", "expected"),
    [("good", set()), ("missing-file", {"file usr/share/header.txt", "test convert"})],
)
def test_appimage(tmp_path: Path, defect: str, expected: set[str]) -> None:
    linux.appimage(tmp_path / "demo.AppImage", defect)
    code, checks, _ = run(tmp_path, APPIMAGE)
    assert failed(checks) == expected
    assert code == (1 if expected else 0)


def test_timeout_processes_and_user_data(tmp_path: Path, monkeypatch, capsys) -> None:
    linux.tar_gz(tmp_path / "demo.tar.gz")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-of-the-job")
    tests = [
        {"name": "hangs", "args": ["hang"], "timeout": 2},
        {"name": "stays", "args": ["hang"], "stays_running": 2, "output_contains": "started"},
        {"name": "does not stay", "args": ["--help"], "stays_running": 2},
        {"name": "background", "args": ["background"]},
        {"name": "hostile", "args": ["command"]},
        {"name": "env", "args": ["env"], "env": {"A": "$(id) b"}, "output_contains": "A=$(id) b"},
        {"name": "settings", "args": ["settings"]},
    ]
    code, checks, _ = run(tmp_path, {**TAR, "tests": tests})
    assert code == 1
    assert failed(checks) == {
        "test hangs", "test does not stay", "test hostile", "leftover files",
    }  # fmt: skip
    assert "did not end in 2 seconds" in checks["test hangs"]["message"]
    assert "/home/pst/.config" in checks["leftover files"]["message"]
    assert "secret-of-the-job" not in checks["test env"]["output"]
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    assert "| ::error::fake" in lines
    assert not [line for line in lines if line.startswith(("::error::", "##["))]

    kept = {**TAR, "tests": tests[-1:], "uninstall": {"keep": ["/home/pst/.config/demo/**"]}}
    code, checks, _ = run(tmp_path, kept)
    assert code == 0, checks


def test_not_required_and_containers_are_removed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("secrets.token_hex", lambda size: "removal-test")
    linux.tar_gz(tmp_path / "demo.tar.gz", "bad-exit")
    code, _, result = run(tmp_path, {**TAR, "required": False})
    assert (code, result["status"]) == (0, "failed")
    command = ["docker", "ps", "-aq", "--filter", "name=package-smoke-test-removal-test"]
    assert subprocess.run(command, capture_output=True, text=True, check=True).stdout == ""


def test_missing_image_is_an_error(tmp_path: Path) -> None:
    linux.tar_gz(tmp_path / "demo.tar.gz")
    image = "ghcr.io/package-smoke-test/does-not-exist:1"
    code, checks, _ = run(tmp_path, {**TAR, "image": image})
    assert (code, failed(checks)) == (1, {"environment"})
