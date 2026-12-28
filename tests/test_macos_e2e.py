"""Real packages on a disposable Mac. Elsewhere the CLI refuses to install."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fixtures import macos
from helpers import COMMON, failed, run

pytestmark = pytest.mark.macos_e2e

APP = "PST Demo.app/Contents"
DEFECTS = {
    "good": set(),
    "missing-file": {"test convert"},
    "bad-exit": {"test help"},
    "wrong-version": {"version"},
}
REMOVE = "rm -rf '/Applications/PST Demo.app' && pkgutil --forget invalid.example.pst-demo"


@pytest.fixture(autouse=True)
def clean_machine():
    yield
    subprocess.run(["sudo", "-n", "sh", "-c", REMOVE], capture_output=True)


@pytest.mark.parametrize("defect", DEFECTS)
def test_dmg(tmp_path: Path, defect: str) -> None:
    macos.dmg(tmp_path / "demo.dmg", defect)
    package = {**COMMON, "type": "dmg", "artifact": "demo.dmg", "package_version": "1.2.3"}
    code, checks, _ = run(tmp_path, {**package, "executable": f"{APP}/MacOS/demo"})
    assert failed(checks) == DEFECTS[defect], checks
    assert code == (1 if DEFECTS[defect] else 0)


@pytest.mark.parametrize("defect", [*DEFECTS, "no-uninstaller", "broken-uninstaller"])
def test_pkg(tmp_path: Path, defect: str) -> None:
    macos.pkg(tmp_path / "demo.pkg", defect)
    command = {"broken-uninstaller": "true"}.get(defect, REMOVE)
    package = {
        **COMMON,
        "type": "pkg",
        "artifact": "demo.pkg",
        "package_version": "1.2.3",
        "executable": f"/Applications/{APP}/MacOS/demo",
        "uninstall": {"command": ["sudo", "-n", "sh", "-c", command]},
    }
    if defect == "no-uninstaller":
        del package["uninstall"]
    code, checks, _ = run(tmp_path, package)
    expected = {"leftover files"} if defect == "broken-uninstaller" else DEFECTS.get(defect, set())
    assert failed(checks) == expected, checks
    assert code == (1 if expected else 0)
    if defect == "no-uninstaller":
        assert checks["uninstall"]["status"] == "skipped"
