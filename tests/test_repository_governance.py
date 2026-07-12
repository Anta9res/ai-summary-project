from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_mit_license_has_approved_copyright_line():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")

    assert license_text.startswith("MIT License")
    assert "Copyright (c) 2026 Anta9res" in license_text


def test_github_governance_baseline_exists():
    required = [
        ".github/workflows/ci.yml",
        ".github/dependabot.yml",
        ".github/CODEOWNERS",
        ".github/pull_request_template.md",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        ".github/ISSUE_TEMPLATE/feature_request.yml",
        ".github/ISSUE_TEMPLATE/config.yml",
        "SECURITY.md",
        "CONTRIBUTING.md",
    ]

    assert all((ROOT / path).is_file() for path in required)


def test_ci_is_offline_by_default_and_smoke_tests_wheel():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "permissions:\n  contents: read" in workflow
    assert "python -m pytest tests/ -q" in workflow
    assert "ai-summary.exe --version" in workflow
    assert "DASHSCOPE_API_KEY" not in workflow
    assert "OPENCODE_API_KEY" not in workflow


def test_documented_release_version_is_unified():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (ROOT / "docs/CHANGELOG.md").read_text(encoding="utf-8")

    assert "**版本**: v1.5.0" in readme
    assert "## v1.5.0" in changelog
