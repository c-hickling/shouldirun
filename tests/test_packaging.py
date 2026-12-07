import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build the sdist")
def test_sdist_contents(tmp_path: Path) -> None:
    subprocess.run(
        ["uv", "build", "--sdist", "--out-dir", str(tmp_path)],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    (sdist,) = tmp_path.glob("*.tar.gz")
    with tarfile.open(sdist) as tar:
        # Strip the leading "shouldirun-<version>/" directory.
        names = {name.split("/", 1)[1] for name in tar.getnames() if "/" in name}

    for required in (
        "src/shouldirun/cli.py",
        "tests/test_cli.py",
        "examples/monorepo/shouldirun.yaml",
        "CHANGELOG.md",
        "LICENSE",
    ):
        assert required in names
    for forbidden in (".superpowers/", "docs/", ".github/"):
        assert not any(forbidden in name for name in names), forbidden
    assert "shouldirun.yaml" not in names
