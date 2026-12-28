"""Writes the results for people, for GitHub and for other programs."""

from __future__ import annotations

import html
import json
import platform
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .runner import FAILED, PASSED, SKIPPED, Check, PackageResult

_MARK = {PASSED: "PASS", FAILED: "FAIL", SKIPPED: "SKIP"}
_ICON = {PASSED: "✅", FAILED: "❌", SKIPPED: "⚠️"}


def is_ok(results: list[PackageResult]) -> bool:
    """At least one package was tested and no required package failed."""
    tested = any(result.status != SKIPPED for result in results)
    return tested and not any(r.status == FAILED and r.required for r in results)


def verdict(results: list[PackageResult]) -> str:
    counts = Counter(result.status for result in results)
    parts = [f"{counts[s]} {s}" for s in (PASSED, FAILED, SKIPPED) if counts[s]]
    if optional := sum(r.status == FAILED and not r.required for r in results):
        parts.append(f"{optional} of the failed not required")
    numbers = ", ".join(parts)
    if counts[PASSED] + counts[FAILED] == 0:
        return f"FAILED: no package was tested ({numbers})"
    return f"{'PASSED' if is_ok(results) else 'FAILED'}: {numbers}"


def console(check: Check) -> str:
    lines = [f"  {_MARK[check.status]}  {_plain(check.name)}: {_plain(check.message)}"]
    if check.status == FAILED and check.output.strip():
        lines += check.output.rstrip().splitlines()[-15:]
    # A line which begins with '::' would be a command for GitHub Actions, and the
    # output of a tested program must not give commands.
    return "\n".join([lines[0].replace("\n", "\n        | "), *(f"        | {_plain(x)}"
                                                              for x in lines[1:])])  # fmt: skip


def _plain(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", text)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)


def write_all(results: list[PackageResult], directory: Path) -> str:
    """Writes the files and returns the Markdown summary."""
    directory.mkdir(parents=True, exist_ok=True)
    data = {
        "format": 1,
        "tool_version": __version__,
        "host": platform.platform(),
        "ok": is_ok(results),
        "verdict": verdict(results),
        "packages": [asdict(result) for result in results],
    }
    text = json.dumps(data, indent=2, ensure_ascii=False)
    (directory / "report.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    ET.ElementTree(junit(results)).write(
        directory / "junit.xml", encoding="utf-8", xml_declaration=True
    )
    summary = markdown(results)
    (directory / "summary.md").write_text(summary, encoding="utf-8", newline="\n")
    return summary


def junit(results: list[PackageResult]) -> ET.Element:
    root = ET.Element("testsuites", name="package-smoke-test")
    for result in results:
        counts = Counter(check.status for check in result.checks)
        suite = ET.SubElement(
            root, "testsuite", name=_xml(result.name), tests=str(len(result.checks)),
            failures=str(counts[FAILED]), skipped=str(counts[SKIPPED]), errors="0",
            time=f"{sum(check.seconds for check in result.checks):.2f}",
        )  # fmt: skip
        for check in result.checks:
            case = ET.SubElement(
                suite, "testcase", classname=f"package-smoke-test.{_xml(result.name)}",
                name=_xml(check.name), time=f"{check.seconds:.2f}",
            )  # fmt: skip
            if check.status != PASSED:
                tag = "failure" if check.status == FAILED else "skipped"
                ET.SubElement(case, tag, message=_xml(check.message))
            if check.output:
                ET.SubElement(case, "system-out").text = _xml(check.output)
    return root


def _xml(text: str) -> str:
    return re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", _plain(text))


def _cell(text: str) -> str:
    """Text of the package can be anything, so it must not become markup."""
    text = html.escape(_plain(text), quote=False)
    text = re.sub(r"([\\`*_\[\]|~#@])", lambda m: f"&#{ord(m[1])};", text)
    # GitHub would turn a bare address into a link
    return text.replace("://", ":&#47;&#47;").replace("\n", "<br>")


def markdown(results: list[PackageResult]) -> str:
    lines = [f"## Package Smoke Test: {verdict(results)}", ""]
    for result in results:
        optional = "" if result.required else " (not required)"
        lines += [f"### {_ICON[result.status]} {_cell(result.name)}: {result.status}{optional}", ""]
        if result.file:
            lines += [f"{_cell(result.file)}, tested in: {_cell(result.environment or 'nothing')}"]
            lines += [f"SHA-256: <code>{result.sha256}</code>", ""]
        lines += ["| | Check | Result | Seconds |", "| --- | --- | --- | ---: |"]
        for check in result.checks:
            lines.append(
                f"| {_ICON[check.status]} {check.status} | {_cell(check.name)} "
                f"| {_cell(check.message)} | {check.seconds:.1f} |"
            )
        lines.append("")
        for check in result.checks:
            if check.status == FAILED and check.output.strip():
                tail = "\n".join(_plain(check.output).rstrip().splitlines()[-30:])
                lines += [f"<details><summary>Output of {_cell(check.name)}</summary>", ""]
                lines += [
                    f"<pre>{html.escape(tail)}</pre>".replace("\n", "&#10;"),
                    "</details>",
                    "",
                ]
    return "\n".join(lines) + "\n"


def annotation(result: PackageResult, check: Check) -> str:
    """A GitHub Actions error, shown at the top of the job."""

    def escape(text: str) -> str:
        return _plain(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    level = "error" if result.required else "warning"
    title = escape(f"{result.name}, {check.name}").replace(":", "%3A").replace(",", "%2C")
    return f"::{level} title={title}::{escape(check.message)}"
