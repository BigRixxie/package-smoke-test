from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from package_smoke_test import artifact, process, report
from package_smoke_test.config import Package
from package_smoke_test.errors import CheckFailed
from package_smoke_test.runner import FAILED, PASSED, SKIPPED, Check, PackageResult, _Run
from package_smoke_test.targets.base import glob_match, topmost, unexpected
from package_smoke_test.targets.windows import _program


def package(**values) -> Package:
    return Package(
        **{"name": "a", "type": "zip", "artifact": Path("a"), "executable": "a", **values}
    )


# process


def python(code: str, **options) -> process.Completed:
    return process.run([sys.executable, "-c", code], **{"timeout": 30, **options})


def test_run() -> None:
    done = python("import sys; print(sys.stdin.read() + 'ż'.encode().hex()); sys.exit(3)")
    assert (done.exit_code, done.output.strip(), done.timed_out) == (3, "c5bc", False)
    with pytest.raises(CheckFailed, match="cannot start"):
        process.run(["does-not-exist-pst"], timeout=5)


CHILD = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', {!r}])"


def test_time_limit_ends_children(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    child = f"import time; time.sleep(3); open({str(marker)!r}, 'w')"
    start = time.monotonic()
    done = python(CHILD.format(child) + "; import time; time.sleep(60)", timeout=1.5)
    assert done.timed_out
    assert time.monotonic() - start < 15
    time.sleep(3)
    assert not marker.exists()


def test_settle_waits_for_children(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    child = f"import time; time.sleep(1); open({str(marker)!r}, 'w')"
    done = python(CHILD.format(child), settle=20)
    assert marker.exists()
    assert not done.lingering
    done = python(CHILD.format("import time; time.sleep(60)"), settle=0.5)
    assert done.lingering


def test_endless_output(monkeypatch) -> None:
    monkeypatch.setattr(process, "MAX_OUTPUT", 100_000)
    with pytest.raises(CheckFailed, match="wrote more than"):
        python("while True: print('x' * 1000)")


# artifact


def test_artifact_and_checksums(tmp_path: Path) -> None:
    with pytest.raises(CheckFailed, match="no file matches"):
        artifact.find(package(artifact=tmp_path / "*.zip"), tmp_path)
    (tmp_path / "a.zip").write_bytes(b"PK\x03\x04")
    path = artifact.find(package(artifact=tmp_path / "*.zip"), tmp_path)
    digest = hashlib.sha256(b"PK\x03\x04").hexdigest()
    assert artifact.sha256(path) == digest
    artifact.check_type(package(), path)
    with pytest.raises(CheckFailed, match="is not a Debian package"):
        artifact.check_type(package(type="deb"), path)

    sums = tmp_path / "SHA256SUMS"
    sums.write_text(f"{'0' * 64}  xa.zip\n{digest.upper()} *dist/a.zip\n")
    assert artifact.expected_sha256(package(checksums=sums), "a.zip", tmp_path) == [digest]
    with pytest.raises(CheckFailed, match="has no SHA-256"):
        artifact.expected_sha256(package(checksums=sums), "b.zip", tmp_path)
    (tmp_path / "b.zip").write_bytes(b"x")
    with pytest.raises(CheckFailed, match="matches 2 files"):
        artifact.find(package(artifact=tmp_path / "*.zip"), tmp_path)


@pytest.mark.parametrize(
    "url",
    ["http://github.com/x", "https://github.com.evil.example/", "https://evil.example/github.com"],
)
def test_redirect_away_from_github(url: str) -> None:
    with pytest.raises(CheckFailed, match="not GitHub"):
        artifact._check_url(url)


# paths


@pytest.mark.parametrize(
    ("path", "pattern", "result"),
    [
        ("/a/b", "/a/*", True), ("/a/b/c", "/a/*", True), ("/a", "/a/*", False),
        ("/a/b/c", "/*/c", False), ("/a/b/c", "/**/c", True), ("/ab", "/a", False),
        ("/a[1]", "/a[1]", True), ("C:\\A\\b", "c:/a", True), ("/a\nb", "/a", False),
    ],
)  # fmt: skip
def test_glob_match(path: str, pattern: str, result: bool) -> None:
    assert glob_match(path, pattern, ignore_case=True) is result


def test_unexpected_files() -> None:
    assert topmost(["/a/b", "/a", "/ab", "/a b"]) == ["/a b", "/a", "/ab"]
    paths = ["/h/app", "/h/app/data", "/h/app/data/x", "/h/app/bin", "/h/app/bin/y"]
    assert unexpected(paths, ["/h/app/data/**"]) == ["/h/app/bin"]
    assert unexpected(paths, []) == ["/h/app"]


@pytest.mark.parametrize(
    ("line", "program"),
    [
        ('"C:\\A B\\un.exe" /x', "C:\\A B\\un.exe"),
        ("C:\\A B\\un.exe /x", "C:\\A B\\un.exe"),
        ("C:\\A.exe.d\\un.exe", "C:\\A.exe.d\\un.exe"),
        ("", ""),
        ("rundll32", ""),
    ],
)
def test_uninstall_string(line: str, program: str) -> None:
    assert _program(line) == program


# runner and reports


@pytest.mark.parametrize(
    ("output", "ok"),
    [
        ("app 1.2.0", True), ("v1.2.0\n", True), ("app-1.2.0.", True), ("app 1.2.0 (x)", True),
        ("11.2.0", False), ("1.2.0.1", False), ("1.2.0a1", False), ("1.2.0-beta", False),
        ("1.2.00", False), ("1x2x0", False), ("", False),
    ],
)  # fmt: skip
def test_version(output: str, ok: bool, tmp_path: Path) -> None:
    class Target:
        def run_app(self, *args) -> process.Completed:
            return process.Completed(["a"], 0, output, 0)

    run = _Run(package(expected_version="1.2.0"), tmp_path, lambda check: None)
    run.program = "a"
    if ok:
        run.version(Target())  # type: ignore[arg-type]
    else:
        with pytest.raises(CheckFailed, match="does not report version"):
            run.version(Target())  # type: ignore[arg-type]


def test_unexpected_error_fails_the_package(tmp_path: Path) -> None:
    run = _Run(package(), tmp_path, lambda check: None)

    def broken() -> str:
        raise RuntimeError("x")

    assert not run.step("a", broken, gate=True)
    assert not run.step("b", lambda: "never")
    assert [c.status for c in run.result.checks] == [FAILED, SKIPPED]


def test_reports(tmp_path: Path) -> None:
    hostile = "\x1b[31m::error::x\n<img src=x> | `a` [l](http://e.example) @user \x00"
    checks = [
        Check("ok", PASSED, "fine"),
        Check("bad", FAILED, hostile, output=hostile),
        Check("not run", SKIPPED, "because"),
    ]
    results = [PackageResult("p", "zip", True, FAILED, "here", "a.zip", "0" * 64, checks)]
    text = report.write_all(results, tmp_path)
    assert "<img" not in text
    # inside <pre> it is shown as it is
    assert "](http" not in text.split("<pre>")[0]
    assert "@user" not in text.split("<pre>")[0]
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert data["ok"] is False
    suite = ET.parse(tmp_path / "junit.xml").getroot()[0]
    assert (suite.get("tests"), suite.get("failures"), suite.get("skipped")) == ("3", "1", "1")
    for line in report.console(checks[1]).splitlines():
        assert not re.match(r"\s*(::|##\[)", line)
    assert "\n" not in report.annotation(results[0], checks[1])

    assert report.is_ok([PackageResult("p", "zip", False, FAILED), PackageResult("q", "zip", True)])
    assert not report.is_ok([PackageResult("p", "zip", True, SKIPPED)])
