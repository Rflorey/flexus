"""The version is the same everywhere it is written."""

import re
import tomllib
from pathlib import Path

import flexus

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_version_is_the_same_everywhere():
    version = tomllib.loads(read("pyproject.toml"))["project"]["version"]
    assert flexus.__version__ == version
    assert re.search(r"^version: (\S+)$", read("CITATION.cff"), re.MULTILINE)[1] == version
    # The newest numbered heading is this release; an Unreleased one may come above it.
    assert re.search(r"^## (\d\S*)$", read("CHANGELOG.md"), re.MULTILINE)[1] == version
    if (ROOT / "uv.lock").exists():  # in the repository, not in the source distribution
        flexus_locked = [p for p in tomllib.loads(read("uv.lock"))["package"]
                         if p["name"] == "flexus"]
        assert [p["version"] for p in flexus_locked] == [version]
