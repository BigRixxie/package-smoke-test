"""Examples in the documentation must be valid configurations."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from package_smoke_test.config import load

ROOT = Path(__file__).parent.parent


def examples() -> list[str]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    return re.findall(r"```yaml\n(version: 1\n.*?)```", text, re.DOTALL)


def test_readme(tmp_path: Path) -> None:
    assert len(examples()) == 2
    for text in examples():
        (tmp_path / "config.yml").write_text(text, encoding="utf-8")
        assert load(tmp_path / "config.yml", {"VERSION": "1.2.3"})


@pytest.mark.parametrize("path", sorted((ROOT / "examples").glob("*.yml")), ids=lambda p: p.name)
def test_example_files(path: Path) -> None:
    assert load(path, {"VERSION": "1.2.3"})
