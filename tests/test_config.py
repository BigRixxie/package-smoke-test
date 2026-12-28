from __future__ import annotations

from pathlib import Path

import pytest

from package_smoke_test.cli import main
from package_smoke_test.config import ReleaseAsset, load
from package_smoke_test.errors import ConfigError

ZIP = "version: 1\npackages:\n  - {name: a, type: zip, artifact: a.zip, executable: a.exe"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_and_variables(tmp_path: Path) -> None:
    text = ZIP + ', expected_version: "${V}", tests: [{args: ["${V}"]}]}\n'
    (package,) = load(write(tmp_path, text), {"V": 'x"], required: false'})
    assert package.artifact == tmp_path / "a.zip"
    assert package.required
    assert package.uninstall.enabled
    assert package.expected_version == 'x"], required: false'
    assert package.tests[0].exit_code == 0


def test_release_asset(tmp_path: Path) -> None:
    text = ZIP.replace("a.zip", "{repo: o/r, tag: v1, asset: a.zip}") + "}"
    assert load(write(tmp_path, text))[0].artifact == ReleaseAsset("o/r", "v1", "a.zip")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[]", "expected a mapping"),
        ("version: 2\npackages: []", "must be 1"),
        ("version: 1", "at least one package"),
        ("a: [", "not valid YAML"),
        (ZIP + ", expected_version: 1.10}", 'Put it in quotes: "1.1"'),
        (ZIP + ", exepcted_version: x}", "did you mean 'expected_version'?"),
        (ZIP + ", image: debian}", "only for Linux"),
        (ZIP + ", sha256: abc}", "64 hexadecimal"),
        (ZIP + ", timeout: 0}", "between 0 and 7200"),
        (ZIP + ", required: 'no'}", "expected true or false"),
        (ZIP + ", files: ['${X}']}", "pass --var X=VALUE"),
        (ZIP + ", tests: [{creates: ['../x']}]}", "inside the test directory"),
        (ZIP + ", tests: [{output_matches: '('}]}", "not a regular expression"),
        (ZIP + ", tests: [{stays_running: 5, exit_code: 0}]}", "cannot be combined"),
        (ZIP + "}\n  - {name: A, type: zip, artifact: a, executable: a}", "more than once"),
        (ZIP.replace("name: a", "name: ../a") + "}", "use only letters"),
        (ZIP.replace("zip,", "rpm,", 1) + "}", "'rpm' is not supported"),
        (ZIP.replace("zip,", "deb,", 1) + "}", "'image' is missing"),
        (ZIP.replace("zip,", "deb,", 1) + ", image: --privileged}", "not a container image"),
        (ZIP.replace("a.zip", "{repo: o/.., tag: v, asset: a}") + "}", "OWNER/NAME"),
        (ZIP.replace("a.zip", "{repo: o/r, tag: ../v, asset: a}") + "}", "not a valid name"),
        (ZIP.replace("a.zip", "{repo: o/r, tag: v, asset: a/b}") + "}", "without directories"),
    ],
)
def test_errors(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError) as error:
        load(write(tmp_path, text))
    assert message in str(error.value)


def test_exit_codes(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr("package_smoke_test.runner.current_system", lambda: "Windows")
    config = write(tmp_path, ZIP + "}")
    report = ["--report-dir", str(tmp_path / "report")]
    assert main(["check", "-c", str(config)]) == 0
    # never installs on a computer of a person without being told to
    assert main(["run", "-c", str(config), *report]) == 2
    assert "--allow-host-install" in capsys.readouterr().err
    assert main(["run", "-c", str(config), "-p", "absent", *report]) == 2
    # a self-hosted runner is not thrown away
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    assert main(["run", "-c", str(config), *report]) == 2
    # nothing was tested, so the result is not a success
    monkeypatch.setattr("package_smoke_test.runner.current_system", lambda: "Linux")
    assert main(["run", "-c", str(config), *report]) == 1
    assert "FAILED: no package was tested (1 skipped)" in capsys.readouterr().out
    assert main(["run", "-c", str(config), "-p", "a", *report]) == 2
