"""Reads and validates the YAML configuration. See docs/configuration.md."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

TYPES = {
    "msi": "Windows",
    "nsis": "Windows",
    "inno": "Windows",
    "zip": "Windows",
    "deb": "Linux",
    "tar.gz": "Linux",
    "appimage": "Linux",
    "dmg": "macOS",
    "pkg": "macOS",
}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_IMAGE = re.compile(r"[a-z0-9][A-Za-z0-9._/:@-]*")
_REPO = re.compile(r"[A-Za-z0-9-]+/(?!\.\.?$)[A-Za-z0-9._-]+")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")


@dataclass(frozen=True)
class ReleaseAsset:
    repo: str
    tag: str
    asset: str


@dataclass(frozen=True)
class SmokeTest:
    name: str
    args: list[str]
    executable: str | None = None
    exit_code: int = 0
    output_contains: list[str] = field(default_factory=list)
    output_matches: str | None = None
    inputs: list[Path] = field(default_factory=list)
    creates: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    timeout: float = 60
    stays_running: float | None = None


@dataclass(frozen=True)
class Uninstall:
    enabled: bool = True
    keep: list[str] = field(default_factory=list)
    command: list[str] = field(default_factory=list)
    entry: str | None = None


@dataclass(frozen=True)
class Package:
    name: str
    type: str
    artifact: Path | ReleaseAsset
    executable: str | None = None
    sha256: str | None = None
    checksums: Path | str | None = None
    image: str | None = None
    install_dir: str | None = None
    install_args: list[str] = field(default_factory=list)
    expected_version: str | None = None
    version_args: list[str] = field(default_factory=lambda: ["--version"])
    package_version: str | None = None
    files: list[str] = field(default_factory=list)
    shortcuts: list[str] = field(default_factory=list)
    on_path: list[str] = field(default_factory=list)
    watch: list[str] = field(default_factory=list)
    tests: list[SmokeTest] = field(default_factory=list)
    uninstall: Uninstall = field(default_factory=Uninstall)
    timeout: float = 300
    required: bool = True

    @property
    def system(self) -> str:
        return TYPES[self.type]


class _Section:
    """One mapping of the file. Every key must be read, so misspelled keys are reported."""

    def __init__(self, data: Any, where: str, known: set[str]):
        if not isinstance(data, dict):
            raise ConfigError(f"{where}: expected a mapping, got {_kind(data)}")
        self.data = data
        self.where = where
        for key in data:
            if key not in known:
                close = difflib.get_close_matches(str(key), sorted(known), 1)
                hint = f", did you mean '{close[0]}'?" if close else ""
                raise ConfigError(f"{where}: unknown key '{key}'{hint}")

    def fail(self, key: str, problem: str) -> ConfigError:
        return ConfigError(f"{self.where}.{key}: {problem}")

    def text(self, key: str) -> str | None:
        value = self.data.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise self.fail(key, f'expected text, got {_kind(value)}. Put it in quotes: "{value}"')
        if not value or "\0" in value:
            raise self.fail(key, "must not be empty")
        return value

    def required(self, key: str) -> str:
        value = self.text(key)
        if value is None:
            raise ConfigError(f"{self.where}: '{key}' is missing")
        return value

    def texts(self, key: str) -> list[str]:
        value = self.data.get(key)
        if value is None:
            return []
        items = [value] if isinstance(value, str) else value
        if not isinstance(items, list):
            raise self.fail(key, f"expected a list, got {_kind(value)}")
        for item in items:
            if not isinstance(item, str) or "\0" in item:
                raise self.fail(
                    key, f'expected text, got {_kind(item)}. Put it in quotes: "{item}"'
                )
        return items

    def flag(self, key: str, default: bool) -> bool:
        value = self.data.get(key, default)
        if not isinstance(value, bool):
            raise self.fail(key, f"expected true or false, got {_kind(value)}")
        return value

    def seconds(self, key: str, default: float) -> float:
        value = self.data.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 7200:
            raise self.fail(key, "expected seconds between 0 and 7200")
        return float(value)


def _kind(value: Any) -> str:
    return "nothing" if value is None else type(value).__name__


def _substitute(value: Any, variables: dict[str, str], where: str) -> Any:
    """Puts --var values into parsed text, so a value can never add YAML structure."""
    if isinstance(value, dict):
        return {k: _substitute(v, variables, f"{where}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v, variables, f"{where}[{i}]") for i, v in enumerate(value)]
    if not isinstance(value, str):
        return value

    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name not in variables:
            raise ConfigError(f"{where}: ${{{name}}} has no value, pass --var {name}=VALUE")
        return variables[name]

    return re.sub(r"\$\{(\w+)\}", replace, value)


def load(path: Path, variables: dict[str, str] | None = None) -> list[Package]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error.strerror}") from error
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} is not valid YAML: {error}") from error
    top = _Section(data, "config", {"version", "packages"})
    if data.get("version") != 1 or isinstance(data.get("version"), bool):
        raise ConfigError("config.version: must be 1, the only version of this format")
    packages = data.get("packages")
    if not isinstance(packages, list) or not packages:
        raise top.fail("packages", "expected a list with at least one package")
    base = path.resolve().parent
    result = []
    for number, item in enumerate(packages):
        where = f"packages[{number}]"
        result.append(_package(_substitute(item, variables or {}, where), where, base))
    names = [p.name.lower() for p in result]
    for name in names:
        if names.count(name) > 1:
            raise ConfigError(f"packages: the name '{name}' is used more than once")
    return result


_PACKAGE_KEYS = {
    "name", "type", "artifact", "executable", "sha256", "checksums", "image", "install_dir",
    "install_args", "expected_version", "version_args", "package_version", "files", "shortcuts",
    "on_path", "watch", "tests", "uninstall", "timeout", "required",
}  # fmt: skip


def _package(data: Any, where: str, base: Path) -> Package:
    section = _Section(data, where, _PACKAGE_KEYS)
    name = section.required("name")
    if not _NAME.fullmatch(name):
        raise section.fail("name", "use only letters, digits, '.', '_' and '-'")
    kind = section.required("type")
    if kind not in TYPES:
        raise section.fail("type", f"'{kind}' is not supported, use one of: {', '.join(TYPES)}")

    image = section.text("image")
    if TYPES[kind] == "Linux":
        if image is None:
            raise ConfigError(
                f"{where}: 'image' is missing. Name the container image of the system "
                "the package is made for, for example debian:13"
            )
        if not _IMAGE.fullmatch(image):
            raise section.fail("image", f"'{image}' is not a container image name")
    elif image is not None:
        raise section.fail("image", "is only for Linux packages")
    install_dir = section.text("install_dir")
    if install_dir and kind in ("deb", "tar.gz", "zip", "appimage", "pkg"):
        raise section.fail("install_dir", f"has no meaning for {kind}")
    if section.data.get("shortcuts") and TYPES[kind] == "macOS":
        raise section.fail("shortcuts", "is not available on macOS")
    if section.data.get("install_args") and kind not in ("msi", "nsis", "inno"):
        raise section.fail("install_args", f"has no meaning for {kind}")

    artifact, checksums = _artifact(section, base)
    sha256 = section.text("sha256")
    if sha256 and not _SHA256.fullmatch(sha256):
        raise section.fail("sha256", "expected 64 hexadecimal digits")

    executable = section.text("executable")
    if executable is None and kind != "appimage":
        raise ConfigError(f"{where}: 'executable' is missing")
    tests = section.data.get("tests") or []
    if not isinstance(tests, list):
        raise section.fail("tests", "expected a list")
    return Package(
        name=name,
        type=kind,
        artifact=artifact,
        executable=executable,
        sha256=sha256.lower() if sha256 else None,
        checksums=checksums,
        image=image,
        install_dir=install_dir,
        install_args=section.texts("install_args"),
        expected_version=section.text("expected_version"),
        version_args=section.texts("version_args") if "version_args" in data else ["--version"],
        package_version=section.text("package_version"),
        files=section.texts("files"),
        shortcuts=section.texts("shortcuts"),
        on_path=section.texts("on_path"),
        watch=section.texts("watch"),
        tests=[_test(item, f"{where}.tests[{i}]", base) for i, item in enumerate(tests)],
        uninstall=_uninstall(data.get("uninstall"), f"{where}.uninstall"),
        timeout=section.seconds("timeout", 300),
        required=section.flag("required", True),
    )


def _artifact(section: _Section, base: Path) -> tuple[Path | ReleaseAsset, Path | str | None]:
    checksums = section.text("checksums")
    if not isinstance(section.data.get("artifact"), dict):
        return base / section.required("artifact"), base / checksums if checksums else None
    release = _Section(
        section.data["artifact"], f"{section.where}.artifact", {"repo", "tag", "asset"}
    )
    repo = release.required("repo")
    if not _REPO.fullmatch(repo):
        raise release.fail("repo", "expected OWNER/NAME of a GitHub repository")
    for key in ("tag", "asset"):
        value = release.required(key)
        if value.startswith("/") or ".." in value.split("/") or "\\" in value:
            raise release.fail(key, f"'{value}' is not a valid name")
    asset = release.required("asset")
    for value in (asset, checksums or "x"):
        if "/" in value or "\\" in value or ":" in value or value in (".", ".."):
            raise release.fail("asset", f"'{value}' must be a file name without directories")
    return ReleaseAsset(repo, release.required("tag"), asset), checksums


_TEST_KEYS = {
    "name", "args", "executable", "exit_code", "output_contains", "output_matches", "inputs",
    "creates", "env", "timeout", "stays_running",
}  # fmt: skip


def _test(data: Any, where: str, base: Path) -> SmokeTest:
    section = _Section(data, where, _TEST_KEYS)
    args = section.texts("args")
    exit_code = data.get("exit_code", 0)
    if isinstance(exit_code, bool) or not isinstance(exit_code, int):
        raise section.fail("exit_code", "expected a whole number")
    pattern = section.text("output_matches")
    if pattern:
        try:
            re.compile(pattern)
        except re.error as error:
            raise section.fail("output_matches", f"not a regular expression: {error}") from error
    creates = section.texts("creates")
    for name in creates:
        if name.startswith(("/", "~")) or re.search(r"(^|[\\/])\.\.([\\/]|$)|[\\:]", name):
            raise section.fail("creates", f"'{name}' must be a path inside the test directory")
    env = _Section(data.get("env") or {}, f"{where}.env", set(data.get("env") or {}))
    for key in env.data:
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_]\w*", key):
            raise section.fail("env", f"'{key}' is not a variable name")
    stays = section.seconds("stays_running", 10) if "stays_running" in data else None
    if stays and "exit_code" in data:
        raise section.fail("stays_running", "cannot be combined with exit_code")
    return SmokeTest(
        name=section.text("name") or " ".join(args) or "run without arguments",
        args=args,
        executable=section.text("executable"),
        exit_code=exit_code,
        output_contains=section.texts("output_contains"),
        output_matches=pattern,
        inputs=[base / item for item in section.texts("inputs")],
        creates=creates,
        env={key: env.required(key) for key in env.data},
        timeout=section.seconds("timeout", 60),
        stays_running=stays,
    )


def _uninstall(data: Any, where: str) -> Uninstall:
    if data is None or isinstance(data, bool):
        return Uninstall(enabled=data is not False)
    section = _Section(data, where, {"keep", "command", "entry"})
    return Uninstall(True, section.texts("keep"), section.texts("command"), section.text("entry"))
