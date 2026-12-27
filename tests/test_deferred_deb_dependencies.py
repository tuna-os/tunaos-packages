"""Verify that unpublished queue peers are the only deferred deb dependencies."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402


def _recipe(name: str) -> dict:
    return tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")


def _check_deferred_dependencies(tmp_path: Path, log: str, allowlist: str) -> subprocess.CompletedProcess[str]:
    apt_log = tmp_path / "apt-install.log"
    apt_log.write_text(log, encoding="utf-8")
    return subprocess.run(
        [
            "bash",
            str(ROOT / "scripts" / "check-deferred-deb-dependencies.sh"),
            str(apt_log),
            allowlist,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_trixie_deferrals_preserve_runtime_dependencies() -> None:
    expected = {
        "cosmic-comp": ["cosmic-icon-theme"],
        "cosmic-launcher": ["cosmic-icon-theme"],
        "cosmic-session": ["cosmic-comp", "cosmic-icon-theme", "cosmic-launcher"],
    }
    for name, deferred in expected.items():
        recipe = _recipe(name)
        tideforge.validate(recipe, "trixie")
        verify = tideforge.verify_metadata(recipe, "trixie")
        assert verify["deferred_runtime_dependencies"] == deferred
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "tideforge.py"),
                "verify",
                str(ROOT / "packages" / name / "package.yaml"),
                "--target",
                "trixie",
                "--field",
                "deferred_runtime_dependencies",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.splitlines() == deferred
        runtime = tideforge.target_runtime_dependencies(recipe, "trixie")
        control = tideforge.render_deb(recipe, "trixie")["debian/control"]
        for dependency in runtime:
            assert dependency.split()[0] in control


def test_recipe_cannot_defer_a_non_runtime_dependency() -> None:
    recipe = _recipe("cosmic-session")
    recipe["verify"]["targets"]["trixie"]["deferred_runtime_dependencies"] = [
        "libx11-6"
    ]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe, "trixie")


def test_deferred_install_allows_only_declared_unpublished_peers(tmp_path: Path) -> None:
    log = """\
The following packages have unmet dependencies:
 cosmic-session : Depends: cosmic-comp (>= 1.9.0) but it is not installable
                  Depends: cosmic-icon-theme (>= 1.9.0) but it is not installable
E: Unable to correct problems, you have held broken packages.
"""
    result = _check_deferred_dependencies(
    tmp_path, log, "cosmic-comp\ncosmic-icon-theme"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["cosmic-comp", "cosmic-icon-theme"]


def test_deferred_install_rejects_unlisted_missing_dependencies(tmp_path: Path) -> None:
    log = """\
The following packages have unmet dependencies:
 cosmic-session : Depends: cosmic-comp (>= 1.9.0) but it is not installable
                  Depends: libx11-6 but it is not installable
E: Unable to correct problems, you have held broken packages.
"""
    result = _check_deferred_dependencies(tmp_path, log, "cosmic-comp")
    assert result.returncode != 0


def test_deferred_install_rejects_non_dependency_failures(tmp_path: Path) -> None:
    result = _check_deferred_dependencies(
        tmp_path,
        "E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?\n",
        "cosmic-comp",
    )
    assert result.returncode != 0


APT3_COSMIC_COMP_CONFLICT = """\
E: Unable to satisfy dependencies. Reached two conflicting decisions:
   1. cosmic-comp:amd64=1.0 is selected for install
   2. cosmic-comp:amd64 Depends cosmic-icon-theme:amd64 (>= 1.9.0)
      but none of the choices are installable:
      [no choices]
"""


def test_apt3_deferred_install_allows_declared_peer(tmp_path: Path) -> None:
    result = _check_deferred_dependencies(
        tmp_path, APT3_COSMIC_COMP_CONFLICT, "cosmic-icon-theme"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["cosmic-icon-theme"]


def test_apt3_deferred_install_rejects_unlisted_dependency(tmp_path: Path) -> None:
    log = APT3_COSMIC_COMP_CONFLICT.replace(
        "Depends cosmic-icon-theme:amd64 (>= 1.9.0)",
        "Depends libx11-6:amd64 (>= 2:1.8.12)",
    )
    result = _check_deferred_dependencies(tmp_path, log, "cosmic-icon-theme")
    assert result.returncode != 0


def test_apt3_deferred_install_rejects_unrelated_error(tmp_path: Path) -> None:
    log = APT3_COSMIC_COMP_CONFLICT + "E: Unable to fetch some archives\n"
    result = _check_deferred_dependencies(
        tmp_path, log, "cosmic-icon-theme"
    )
    assert result.returncode != 0


# Captured from trixie's apt-get 3.0.4. Its default solver is still the internal
# one, which appends the 3.0 solver's report under a second E: line.
APT304_COSMIC_SESSION_CONFLICT = """\
The following packages have unmet dependencies:
 cosmic-session : Depends: cosmic-comp (>= 1.9.0) but it is not installable
                  Depends: cosmic-icon-theme (>= 1.9.0) but it is not installable
                  Depends: cosmic-launcher (>= 1.9.0) but it is not installable
E: Unable to correct problems, you have held broken packages.
E: The following information from --solver 3.0 may provide additional context:
   Unable to satisfy dependencies. Reached two conflicting decisions:
   1. cosmic-session:amd64=1.9.0-1 is selected for install
   2. cosmic-session:amd64 Depends cosmic-comp (>= 1.9.0)
      but none of the choices are installable:
      [no choices]
"""


def test_apt304_internal_solver_report_allows_declared_peers(tmp_path: Path) -> None:
    peers = ["cosmic-comp", "cosmic-icon-theme", "cosmic-launcher"]
    result = _check_deferred_dependencies(
        tmp_path, APT304_COSMIC_SESSION_CONFLICT, "\n".join(peers)
    )
    assert result.returncode == 0, result.stderr
    assert sorted(set(result.stdout.splitlines())) == peers


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # An undeclared peer in either half of the report.
        ("Depends: cosmic-launcher (>= 1.9.0)", "Depends: libx11-6"),
        ("Depends cosmic-comp (>= 1.9.0)", "Depends libx11-6"),
        # The context header must introduce a dependency conflict, nothing else.
        ("   Unable to satisfy dependencies. Reached two conflicting decisions:", "   Broken cache"),
        # A peer that exists but cannot be installed is not a missing peer.
        ("[no choices]", "- cosmic-comp:amd64 is not selected for install"),
    ],
)
def test_apt304_internal_solver_report_still_fails_closed(
    tmp_path: Path, old: str, new: str
) -> None:
    assert old in APT304_COSMIC_SESSION_CONFLICT
    result = _check_deferred_dependencies(
        tmp_path,
        APT304_COSMIC_SESSION_CONFLICT.replace(old, new),
        "cosmic-comp cosmic-icon-theme cosmic-launcher",
    )
    assert result.returncode != 0


def test_tideforge_verify_can_read_recipes_without_deferred_dependencies() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "tideforge.py"),
            "verify",
            str(ROOT / "packages" / "cosmic-bg" / "package.yaml"),
            "--target",
            "trixie",
            "--field",
            "deferred_runtime_dependencies",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "\n"
