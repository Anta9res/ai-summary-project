"""Build a wheel from a clean temporary source tree and inspect the artifact."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_clean_wheel_contains_installable_cli_and_no_dev_trees(tmp_path):
    source = tmp_path / "source"
    wheelhouse = tmp_path / "wheelhouse"
    source.mkdir()
    wheelhouse.mkdir()

    for filename in (
        "pyproject.toml",
        "README.md",
        "requirements.txt",
        "LICENSE",
        "cli.py",
        "qwen_client.py",
        "version.py",
    ):
        shutil.copy2(PROJECT_ROOT / filename, source / filename)
    for dirname in ("config", "core", "extensions", "utils", "tests", "scripts"):
        shutil.copytree(PROJECT_ROOT / dirname, source / dirname)

    subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(wheelhouse),
            str(source),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    wheel = next(wheelhouse.glob("*.whl"))
    extracted = tmp_path / "installed"

    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert {"cli.py", "qwen_client.py", "core/pipeline.py"} <= names
        assert not any(name.startswith(("tests/", "scripts/")) for name in names)
        entry_points_name = next(
            name for name in names if name.endswith(".dist-info/entry_points.txt")
        )
        metadata_name = next(
            name for name in names if name.endswith(".dist-info/METADATA")
        )
        entry_points = archive.read(entry_points_name).decode("utf-8")
        metadata = archive.read(metadata_name).decode("utf-8")
        assert "ai-summary = cli:main" in entry_points
        assert "Version: 1.5.0" in metadata
        assert "unstructured[pdf]" in metadata
        assert "ocrmypdf" not in metadata.lower()
        assert any(
            name.endswith((".dist-info/LICENSE", ".dist-info/licenses/LICENSE"))
            for name in names
        )
        archive.extractall(extracted)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(extracted)
    smoke = subprocess.run(
        [
            sys.executable,
            "-c",
            "import cli, qwen_client; "
            "from core.pipeline import Pipeline; "
            "cli.create_parser().parse_args(['--version'])",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert smoke.returncode == 0, smoke.stderr
    assert "1.5.0" in smoke.stdout
