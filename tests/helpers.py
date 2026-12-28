"""Shared by the end-to-end tests."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from package_smoke_test.cli import main

CONVERT = {
    "name": "convert",
    "args": ["convert", "in.txt", "out.txt"],
    "inputs": ["in.txt"],
    "creates": ["out.txt"],
}
COMMON = {
    "expected_version": "1.2.3",
    "tests": [{"name": "help", "args": ["--help"], "output_contains": "usage: demo"}, CONVERT],
}


def run(tmp_path: Path, package: dict, *args: str) -> tuple[int, dict[str, dict], dict]:
    (tmp_path / "in.txt").write_text("text\n")
    config = tmp_path / "config.yml"
    config.write_text(yaml.safe_dump({"version": 1, "packages": [{"name": "demo", **package}]}))
    report = tmp_path / "report"
    code = main(["run", "-c", str(config), "--report-dir", str(report), *args])
    result = json.loads((report / "report.json").read_text(encoding="utf-8"))["packages"][0]
    return code, {check["name"]: check for check in result["checks"]}, result


def failed(checks: dict[str, dict]) -> set[str]:
    return {name for name, check in checks.items() if check["status"] == "failed"}
