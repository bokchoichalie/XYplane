"""Validation checks for Windows installer config, GitHub Actions, and community/release docs."""

from pathlib import Path

from xyplane import __version__

ROOT = Path(__file__).resolve().parent.parent


def test_inno_setup_script_defines_installer_and_xyp_association():
    iss = ROOT / "packaging" / "xyplane.iss"
    assert iss.is_file()
    text = iss.read_text(encoding="utf-8")
    assert f'#define AppVersion "{__version__}"' in text
    assert "OutputBaseFilename=XYplane-{#AppVersion}-Setup" in text
    assert ".xyp" in text and '"{app}\\XYplane.exe"" ""%1"""' in text
    assert (ROOT / "LICENSE").is_file()
    assert (ROOT / "branding" / "windows" / "xyplane-light.ico").is_file()
    assert "..\\LICENSE" in text and "..\\branding\\windows\\xyplane-light.ico" in text


def test_build_ps1_builds_installer_when_available_and_writes_sha256sums():
    build_ps1 = (ROOT / "packaging" / "build.ps1").read_text(encoding="utf-8")
    assert "[switch]$SkipInstaller" in build_ps1
    assert "xyplane.iss" in build_ps1
    assert "SHA256SUMS.txt" in build_ps1
    assert "Get-FileHash" in build_ps1


def test_github_workflows_cover_ci_and_tag_releases():
    ci = ROOT / ".github" / "workflows" / "ci.yml"
    rel = ROOT / ".github" / "workflows" / "release.yml"
    assert ci.is_file() and rel.is_file()

    ci_text = ci.read_text(encoding="utf-8")
    assert "QT_QPA_PLATFORM: offscreen" in ci_text
    assert "pytest -q -p no:cacheprovider" in ci_text

    rel_text = rel.read_text(encoding="utf-8")
    assert '"v*"' in rel_text
    assert "packaging\\build.ps1 -Clean" in rel_text
    assert "XYplane-*-Setup.exe" in rel_text
    assert "XYplane-*-win64.zip" in rel_text
    assert "SHA256SUMS.txt" in rel_text


def test_readme_site_and_community_docs_present_and_current():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert __version__ in readme
    assert f"XYplane-{__version__}-Setup.exe" in readme
    assert "docs/img/workspace.png" in readme
    assert "SHA256SUMS.txt" in readme

    site = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert f"XYplane-{__version__}-Setup.exe" in site
    assert f"XYplane-{__version__}-win64.zip" in site
    assert "SHA256SUMS.txt" in site

    for rel_path in (
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        ".github/ISSUE_TEMPLATE/bug_report.md",
        ".github/ISSUE_TEMPLATE/feature_request.md",
    ):
        p = ROOT / rel_path
        assert p.is_file(), f"Missing {rel_path}"
        assert p.read_text(encoding="utf-8").strip()

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"[{__version__}]" in changelog
    bug_tpl = (ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.md").read_text(encoding="utf-8")
    assert "Open Logs Folder" in bug_tpl
