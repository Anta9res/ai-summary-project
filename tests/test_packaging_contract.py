"""Offline packaging metadata contract tests."""

from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _pyproject():
    with open(PROJECT_ROOT / "pyproject.toml", "rb") as source:
        return tomllib.load(source)


def test_console_entrypoint_modules_are_included_in_wheel_metadata():
    config = _pyproject()

    assert config["project"]["scripts"]["ai-summary"] == "cli:main"
    assert set(config["tool"]["setuptools"]["py-modules"]) >= {
        "cli",
        "qwen_client",
        "version",
    }
    assert "tests*" in config["tool"]["setuptools"]["packages"]["find"][
        "exclude"
    ]


def test_pyproject_is_the_only_dependency_inventory():
    requirements = (PROJECT_ROOT / "requirements.txt").read_text(
        encoding="utf-8"
    )

    active_lines = [
        line.strip()
        for line in requirements.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert active_lines == [".[all]"]


def test_optional_runtime_dependencies_are_declared_by_capability():
    config = _pyproject()
    optional = config["project"]["optional-dependencies"]

    assert any(item.startswith("pypdfium2") for item in optional["paddleocr"])
    assert any(item.startswith("pywin32") for item in optional["ppt"])
    assert any(item.startswith("python-pptx") for item in optional["ppt"])
    assert any(
        item.startswith("lightrag-hku>=1.4.9.8")
        for item in optional["knowledge-graph"]
    )


def test_unused_ocrmypdf_is_not_a_required_core_dependency():
    config = _pyproject()

    assert not any(
        requirement.lower().startswith("ocrmypdf")
        for requirement in config["project"]["dependencies"]
    )


def test_core_declares_the_supported_unstructured_pdf_extra():
    config = _pyproject()

    assert any(
        requirement.startswith("unstructured[pdf]>=0.18.11,<0.19")
        for requirement in config["project"]["dependencies"]
    )


def test_version_is_loaded_from_one_python_attribute():
    config = _pyproject()

    assert "version" not in config["project"]
    assert "version" in config["project"]["dynamic"]
    assert config["tool"]["setuptools"]["dynamic"]["version"] == {
        "attr": "version.__version__"
    }


def test_package_metadata_points_to_the_real_mit_license():
    config = _pyproject()

    assert config["project"]["license"] == {"file": "LICENSE"}
    assert (PROJECT_ROOT / "LICENSE").is_file()
