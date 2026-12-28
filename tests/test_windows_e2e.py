"""Real installers on a disposable Windows machine. Elsewhere the CLI refuses to install."""

from __future__ import annotations

from pathlib import Path

import pytest
from fixtures import windows
from helpers import COMMON, failed, run

pytestmark = pytest.mark.windows_e2e

INSTALLED = {
    **COMMON,
    "executable": "demo.exe",
    "package_version": "1.2.3",
    "files": ["data/header.txt"],
    "shortcuts": ["PST Demo"],
}
PACKAGES = {
    "nsis": (windows.nsis, {**INSTALLED, "type": "nsis", "artifact": "demo.exe"}),
    "inno": (windows.inno, {**INSTALLED, "type": "inno", "artifact": "demo.exe"}),
    "msi": (
        windows.msi,
        {
            **INSTALLED,
            "type": "msi",
            "artifact": "demo.msi",
            "install_dir": r"%ProgramFiles%\PST Demo",
            "on_path": ["demo"],
        },
    ),
}
DEFECTS = {
    "good": set(),
    "missing-file": {"file data/header.txt", "test convert"},
    "missing-program": {"executable", "shortcut PST Demo"},
    "bad-exit": {"test help"},
    "wrong-version": {"version"},
    "bad-shortcut": {"shortcut PST Demo"},
    "failing-install": {"install"},
    "leftovers": {"leftover files"},
    "broken-uninstaller": {"uninstall", "leftover files"},
}


@pytest.fixture(autouse=True)
def clean_machine():
    """Defects leave files behind on purpose, and the next test needs a clean machine."""
    yield
    windows.clean()


@pytest.mark.parametrize("defect", DEFECTS)
@pytest.mark.parametrize("kind", PACKAGES)
def test_installer(tmp_path: Path, kind: str, defect: str) -> None:
    build, package = PACKAGES[kind]
    build(tmp_path / package["artifact"], defect)
    code, checks, _ = run(tmp_path, package)
    expected = set(DEFECTS[defect])
    if defect == "missing-program" and kind == "msi":
        expected.add("command demo")
    if defect == "broken-uninstaller" and kind == "nsis":
        # the first process of an NSIS uninstaller always returns 0
        expected.remove("uninstall")
    assert failed(checks) == expected, checks
    assert code == (1 if expected else 0)
    if defect == "good":
        assert {check["status"] for check in checks.values()} == {"passed"}
    if defect == "failing-install" and kind == "msi":
        assert "fails on purpose" in checks["install"]["message"]


def test_installer_waits_for_a_dialog(tmp_path: Path) -> None:
    build, package = PACKAGES["nsis"]
    build(tmp_path / "demo.exe", "hangs")
    _, checks, _ = run(tmp_path, {**package, "timeout": 8})
    assert failed(checks) == {"install"}
    assert "dialog" in checks["install"]["message"]


def test_missing_uninstaller(tmp_path: Path) -> None:
    build, package = PACKAGES["nsis"]
    build(tmp_path / "demo.exe", "no-uninstaller")
    _, checks, _ = run(tmp_path, package)
    assert failed(checks) == {"uninstall", "leftover files"}
    assert "does not exist" in checks["uninstall"]["message"]


def test_install_dir_with_spaces(tmp_path: Path) -> None:
    build, package = PACKAGES["nsis"]
    build(tmp_path / "demo.exe", "good")
    folder = tmp_path / "other place"
    args = {"install_args": [f"/D={folder}"], "install_dir": str(folder)}
    code, checks, _ = run(tmp_path, {**package, **args})
    assert code == 0, checks
    assert checks["executable"]["message"].startswith(str(folder))


ZIP = {
    **COMMON,
    "type": "zip",
    "artifact": "demo.zip",
    "executable": "*/demo.exe",
    "files": ["demo-1.2.3/data/header.txt"],
}


@pytest.mark.parametrize(
    ("defect", "expected"),
    [
        ("good", set()),
        ("missing-file", {"file demo-1.2.3/data/header.txt", "test convert"}),
        ("missing-program", {"executable"}),
        ("bad-exit", {"test help"}),
        ("wrong-version", {"version"}),
    ],
)
def test_portable(tmp_path: Path, defect: str, expected: set[str]) -> None:
    windows.portable(tmp_path / "demo.zip", defect)
    code, checks, _ = run(tmp_path, ZIP)
    assert failed(checks) == expected, checks
    assert code == (1 if expected else 0)


def test_timeout_processes_and_user_data(tmp_path: Path, monkeypatch) -> None:
    windows.portable(tmp_path / "demo.zip", "good")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-of-the-job")
    tests = [
        {"name": "hangs", "args": ["hang"], "timeout": 2},
        {"name": "stays", "args": ["hang"], "stays_running": 2},
        {"name": "background", "args": ["background"]},
        {"name": "env", "args": ["env"]},
        {"name": "settings", "args": ["settings"]},
    ]
    code, checks, _ = run(tmp_path, {**ZIP, "tests": tests})
    # uninstall passes only if the background process does not hold demo.exe any more
    assert failed(checks) == {"test hangs", "leftover files"}, checks
    assert code == 1
    assert "PstDemo" in checks["leftover files"]["message"]
    assert "secret-of-the-job" not in checks["test env"]["output"]

    windows.clean()
    keep = {"uninstall": {"keep": [r"%APPDATA%\PstDemo"]}}
    code, checks, _ = run(tmp_path, {**ZIP, "tests": tests[-1:], **keep})
    assert code == 0, checks
