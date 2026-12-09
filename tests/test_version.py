"""The version number must be the same everywhere it is written.

pyproject.toml is read by pip; manifest.json by Claude Desktop (.mcpb).
If they disagree, users see one version and install another.

Note: tomllib (the standard TOML reader) only exists since Python 3.11,
and this project supports 3.10, so we read the version line with a regex.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match, "No version line found in pyproject.toml"
    return match.group(1)


def manifest_version() -> str:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    return manifest["version"]


def test_versions_match():
    assert pyproject_version() == manifest_version(), (
        f"pyproject.toml says {pyproject_version()} but manifest.json says "
        f"{manifest_version()}: update both to the same version."
    )


def test_version_format():
    """MAJOR.MINOR.PATCH, three numbers (Semantic Versioning)."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", pyproject_version())