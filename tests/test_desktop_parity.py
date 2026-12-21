"""Tests for the minimal, falsifiable desktop parity gate (#822)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_desktop_parity",
    ROOT / "scripts" / "check-desktop-parity.py",
)
assert SPEC and SPEC.loader
parity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(parity)

CONTRACT_PATH = ROOT / "manifests" / "desktop-parity.yaml"
FACTORY_PATH = ROOT / "manifests" / "package-factory.yaml"
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "desktop-parity.yml"
ACTIONS_LOCK_PATH = ROOT / ".github" / "workflows" / "actions.lock"


def _contract() -> dict:
    return parity.load_yaml(CONTRACT_PATH)


def _factory() -> dict:
    return parity.load_factory(FACTORY_PATH)


def test_contract_structure_is_valid_against_package_factory() -> None:
    errors = parity.validate_contract_structure(_contract(), _factory())
    assert errors == []
    assert _contract()["enforcement"] == "blocking"


def test_check_structure_rejects_empty_list_for_excluded_cells(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    contract = _contract()
    contract["excluded_cells"] = []
    contract_path = tmp_path / "desktop-parity.yaml"
    contract_path.write_text(yaml.safe_dump(contract), encoding="utf-8")

    rc = parity.main([
        "--contract", str(contract_path),
        "--check-structure",
    ])

    assert rc == 2
    assert "excluded_cells must be a mapping" in capsys.readouterr().err


def test_live_audit_omits_unpublished_editions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unpublished = [
        "wolffish:cosmic",
        "wolffish:gnome",
        "wolffish:kde",
        "wolffish:niri",
        "wolffish:tuna",
        "wolffish:xfce",
        "stingray:cosmic",
    ]
    provenance = {
        "cells": {
            **{
                cell: {"builds": {"verdict": "pass"}}
                for cell in unpublished
            },
            "stingray:gnome": {
                "builds": {"verdict": "pass"},
                "desktop": {"verdict": "pass"},
            },
        }
    }

    def fake_fetch(
        _repo: str,
        _tag: str,
        _package_manager: str,
        _token: str,
        _cache: Path | None = None,
    ) -> tuple[set[str], str | None]:
        return {"base-package"}, None

    monkeypatch.setattr(parity, "ghcr_token", lambda _repo: "fixture-token")
    monkeypatch.setattr(parity, "fetch_ghcr_packages", fake_fetch)
    results = parity.run_live_audit(
        contract=_contract(),
        factory=_factory(),
        provenance=provenance,
        only_variant=None,
        only_desktop=None,
        cache=None,
    )

    assert [result["cell"] for result in results] == ["stingray:gnome"]
    assert results[0]["unmeasured_reasons"] == []


def test_marlin_kde_regression_shape_fails_all_three_checks() -> None:
    """The #133/#822 defect: 338 pkgs vs 480 base, zero KDE pkgs, no session."""
    base_pkgs = {f"base-pkg-{i}" for i in range(480)}
    broken_pkgs = {f"base-pkg-{i}" for i in range(338)}
    result = parity.evaluate_edition(
        variant="marlin",
        desktop="kde",
        package_manager="pacman",
        edition_packages=broken_pkgs,
        base_packages=base_pkgs,
        contract=_contract(),
        session_files=[],
    )
    assert result["verdict"] == "fail"
    assert result["delta"] == -142
    assert result["checks"] == {
        "package_count": "fail",
        "session_file": "fail",
        "core_packages": "fail",
    }
    assert sorted(result["missing_components"]) == [
        "compositor",
        "display_manager",
        "file_manager",
        "portal",
        "shell",
        "terminal",
        "workspace",
    ]


@pytest.mark.parametrize(
    ("variant", "desktop", "pm", "core_pkgs", "session_path"),
    [
        (
            "marlin",
            "kde",
            "pacman",
            [
                "plasma-desktop",
                "plasma-workspace",
                "kwin",
                "sddm",
                "dolphin",
                "konsole",
                "xdg-desktop-portal-kde",
            ],
            "/usr/share/wayland-sessions/plasma.desktop",
        ),
        (
            "sailfin",
            "kde",
            "zypper",
            [
                "plasma6-desktop",
                "plasma6-workspace",
                "kwin6",
                "sddm",
                "dolphin",
                "konsole",
                "xdg-desktop-portal-kde6",
            ],
            "/usr/share/wayland-sessions/plasma6.desktop",
        ),
        (
            "grouper",
            "gnome",
            "apt",
            [
                "gnome-shell",
                "ubuntu-session",
                "mutter-common-bin",
                "gdm3",
                "nautilus",
                "gvfs-daemons",
                "gnome-keyring",
                "xdg-desktop-portal-gnome",
            ],
            "/usr/share/wayland-sessions/ubuntu.desktop",
        ),
        (
            "bonito",
            "xfce",
            "dnf",
            [
                "xfce4-session",
                "xfwm4",
                "Thunar",
                "lightdm",
                "xdg-desktop-portal-gtk",
            ],
            "/usr/share/xsessions/xfce.desktop",
        ),
        (
            "wahoo",
            "gnome",
            "dnf",
            [
                "gnome-shell",
                "gnome-session",
                "mutter",
                "gdm",
                "nautilus",
                "gvfs",
                "oo7-daemon",
                "xdg-desktop-portal-gnome",
            ],
            "/usr/share/wayland-sessions/gnome.desktop",
        ),
        (
            "wolffish",
            "cosmic",
            "apk",
            [
                "cosmic-comp",
                "cosmic-session",
                "cosmic-files",
                "cosmic-greeter",
                "xdg-desktop-portal-cosmic",
            ],
            "/usr/share/wayland-sessions/cosmic.desktop",
        ),
    ],
)
def test_healthy_editions_pass_across_package_managers(
    variant: str,
    desktop: str,
    pm: str,
    core_pkgs: list[str],
    session_path: str,
) -> None:
    base_pkgs = {f"base-{i}" for i in range(100)}
    edition_pkgs = base_pkgs | set(core_pkgs)
    result = parity.evaluate_edition(
        variant=variant,
        desktop=desktop,
        package_manager=pm,
        edition_packages=edition_pkgs,
        base_packages=base_pkgs,
        contract=_contract(),
        session_files=[session_path],
    )
    assert result["verdict"] == "pass"
    assert result["checks"] == {
        "package_count": "pass",
        "session_file": "pass",
        "core_packages": "pass",
    }
    assert result["matched_sessions"] == [session_path]


def test_portage_qlist_package_normalization_passes_for_guppy() -> None:
    raw_lines = [
        "kde-plasma/plasma-desktop-6.5.2",
        "kde-plasma/plasma-workspace-6.5.2-r1",
        "kde-plasma/kwin-6.5.2",
        "gui-apps/sddm-0.21.0",
        "kde-apps/dolphin-25.08.0",
        "kde-apps/konsole-25.08.0",
        "kde-plasma/xdg-desktop-portal-kde-6.5.2",
    ]
    parsed = parity.parse_package_list(raw_lines, "portage")
    base_pkgs = {"sys-apps/systemd-257", "sys-libs/glibc-2.40"}
    base_parsed = parity.parse_package_list(base_pkgs, "portage")
    result = parity.evaluate_edition(
        variant="guppy",
        desktop="kde",
        package_manager="portage",
        edition_packages=parsed | base_parsed,
        base_packages=base_parsed,
        contract=_contract(),
        session_files=["/usr/share/wayland-sessions/plasma.desktop"],
    )
    assert result["verdict"] == "pass"


def test_marker_only_package_db_is_unmeasured_never_passing() -> None:
    empty_db = parity.parse_package_list(["# NO PACKAGE DATABASE IN IMAGE"], "apt")
    assert empty_db == set()
    result = parity.evaluate_edition(
        variant="flounder",
        desktop="kde",
        package_manager="apt",
        edition_packages={
            "kde-plasma-desktop",
            "kwin-wayland",
            "sddm",
            "dolphin",
            "konsole",
            "xdg-desktop-portal-kde",
        },
        base_packages=empty_db,
        contract=_contract(),
        session_files=["/usr/share/wayland-sessions/plasma.desktop"],
    )
    assert result["verdict"] == "unmeasured"
    assert result["checks"]["package_count"] == "unmeasured"


def test_missing_session_file_fails_even_with_packages_installed() -> None:
    base = {f"p{i}" for i in range(50)}
    ed = base | {"niri", "greetd", "gnome-keyring", "xdg-desktop-portal-gnome"}
    result = parity.evaluate_edition(
        variant="sailfin",
        desktop="niri",
        package_manager="zypper",
        edition_packages=ed,
        base_packages=base,
        contract=_contract(),
        session_files=["/usr/share/wayland-sessions/gnome.desktop"],
    )
    assert result["verdict"] == "fail"
    assert result["checks"]["package_count"] == "pass"
    assert result["checks"]["core_packages"] == "pass"
    assert result["checks"]["session_file"] == "fail"


def test_missing_core_package_fails_even_with_count_and_session() -> None:
    base = {f"p{i}" for i in range(50)}
    ed = base | {"cosmic-comp", "cosmic-session", "cosmic-greeter", "extra-pkg"}
    result = parity.evaluate_edition(
        variant="yellowfin",
        desktop="cosmic",
        package_manager="dnf",
        edition_packages=ed,
        base_packages=base,
        contract=_contract(),
        session_files=["/usr/share/wayland-sessions/cosmic.desktop"],
    )
    assert result["verdict"] == "fail"
    assert result["checks"]["package_count"] == "pass"
    assert result["checks"]["session_file"] == "pass"
    assert result["checks"]["core_packages"] == "fail"
    assert sorted(result["missing_components"]) == ["file_manager", "portal"]


def test_provenance_session_verification_and_digest_matching() -> None:
    base = {f"p{i}" for i in range(50)}
    ed = base | {
        "niri",
        "greetd",
        "gnome-keyring",
        "xdg-desktop-portal-gtk",
    }
    matched = parity.evaluate_edition(
        variant="marlin",
        desktop="niri",
        package_manager="pacman",
        edition_packages=ed,
        base_packages=base,
        contract=_contract(),
        provenance_entry={"verdict": "pass", "tested_digest": {"amd64": "sha256:aaa"}},
        image_digest="sha256:aaa",
    )
    assert matched["verdict"] == "pass"
    assert matched["digest_match"] == "match"

    failed = parity.evaluate_edition(
        variant="marlin",
        desktop="niri",
        package_manager="pacman",
        edition_packages=ed,
        base_packages=base,
        contract=_contract(),
        provenance_entry={"verdict": "fail", "tested_digest": {"amd64": "sha256:aaa"}},
        image_digest="sha256:aaa",
    )
    assert failed["verdict"] == "fail"
    assert failed["checks"]["session_file"] == "fail"


def test_cli_image_root_report_only_vs_blocking(tmp_path: Path) -> None:
    rootfs = tmp_path / "rootfs"
    (rootfs / "usr/share/tunaos").mkdir(parents=True)
    (rootfs / "usr/share/wayland-sessions").mkdir(parents=True)
    base_file = tmp_path / "base.txt"
    base_file.write_text("\n".join(f"pkg-{i}" for i in range(20)), encoding="utf-8")

    # Broken marlin:kde rootfs: fewer packages, no session, no KDE packages.
    (rootfs / "usr/share/tunaos/packages.json").write_text(
        json.dumps({"packages": [{"name": f"pkg-{i}"} for i in range(10)]}),
        encoding="utf-8",
    )
    report_json = tmp_path / "report.json"

    rc_report = parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
        "--mode", "report-only",
        "--report-json", str(report_json),
    ])
    assert rc_report == 0
    report = json.loads(report_json.read_text(encoding="utf-8"))
    assert report["summary"]["failed"] == 1

    rc_blocking = parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
        "--mode", "blocking",
    ])
    assert rc_blocking == 1

    # Add required KDE packages and plasma session file -> blocking passes.
    kde_pkgs = [
        "plasma-desktop",
        "plasma-workspace",
        "kwin",
        "sddm",
        "dolphin",
        "konsole",
        "xdg-desktop-portal-kde",
    ]
    all_pkgs = [{"name": f"pkg-{i}"} for i in range(20)] + [
        {"name": name} for name in kde_pkgs
    ]
    (rootfs / "usr/share/tunaos/packages.json").write_text(
        json.dumps({"packages": all_pkgs}), encoding="utf-8"
    )
    (rootfs / "usr/share/wayland-sessions/plasma.desktop").write_text(
        "[Desktop Entry]\nName=Plasma\n", encoding="utf-8"
    )
    rc_pass = parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
        "--mode", "blocking",
    ])
    assert rc_pass == 0


def test_live_audit_fails_exit_2_when_zero_editions_measured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prov_file = tmp_path / "provenance.json"
    prov_file.write_text(
        json.dumps({"cells": {"marlin:kde": {"builds": {"verdict": "pass"}}}}),
        encoding="utf-8",
    )

    def broken_token(_repo: str) -> str:
        raise RuntimeError("ghcr unreachable")

    monkeypatch.setattr(parity, "ghcr_token", broken_token)
    rc = parity.main([
        "--live",
        "--provenance-json", str(prov_file),
        "--mode", "report-only",
    ])
    assert rc == 2


def test_workflow_is_scheduled_and_locked() -> None:
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = workflow.get(True) or workflow.get("on") or {}
    assert "schedule" in triggers
    assert "workflow_dispatch" in triggers
    assert "pull_request" in triggers
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "scripts/check-desktop-parity.py --check-structure" in text
    assert text.count("pyyaml==6.0.3") == 2  # pinned in both jobs
    assert "desktop-parity-report" in text

    lock = yaml.safe_load(ACTIONS_LOCK_PATH.read_text(encoding="utf-8"))
    assert ".github/workflows/desktop-parity.yml" in lock["workflows"]


def test_report_json_leads_with_summary_and_failure_maps(tmp_path: Path) -> None:
    rootfs = tmp_path / "rootfs"
    (rootfs / "usr/share/tunaos").mkdir(parents=True)
    base_file = tmp_path / "base.txt"
    base_file.write_text("\n".join(f"pkg-{i}" for i in range(20)), encoding="utf-8")
    (rootfs / "usr/share/tunaos/packages.json").write_text(
        json.dumps({"packages": [{"name": f"pkg-{i}"} for i in range(10)]}),
        encoding="utf-8",
    )
    report_json = tmp_path / "report.json"
    parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
        "--mode", "report-only",
        "--report-json", str(report_json),
    ])
    report = json.loads(report_json.read_text(encoding="utf-8"))
    assert list(report) == [
        "schema", "issue", "measured_at", "enforcement", "summary",
        "failing_editions", "unmeasured_editions", "editions",
    ]
    edition = report["editions"][0]
    assert report["failing_editions"] == {"marlin:kde": edition["failures"]}
    assert edition["failures"]
    assert report["unmeasured_editions"] == {}


def test_blocking_mode_does_not_fail_on_unmeasured_editions(tmp_path: Path) -> None:
    rootfs = tmp_path / "rootfs"
    (rootfs / "usr/share/tunaos").mkdir(parents=True)
    base_file = tmp_path / "base.txt"
    base_file.write_text("\n".join(f"pkg-{i}" for i in range(20)), encoding="utf-8")
    (rootfs / "usr/share/wayland-sessions").mkdir(parents=True)
    (rootfs / "usr/share/wayland-sessions/plasma.desktop").write_text(
        "[Desktop Entry]\nName=Plasma\n", encoding="utf-8"
    )
    # Empty package database: edition cannot be measured, so it must not block.
    (rootfs / "usr/share/tunaos/packages.json").write_text(
        json.dumps({"packages": []}), encoding="utf-8"
    )
    report_json = tmp_path / "report.json"
    rc = parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
        "--mode", "blocking",
        "--report-json", str(report_json),
    ])
    report = json.loads(report_json.read_text(encoding="utf-8"))
    assert report["summary"]["failed"] == 0
    assert report["summary"]["unmeasured"] == 1
    assert rc == 0


def test_default_contract_mode_blocks_marlin_kde_regression(tmp_path: Path) -> None:
    """The scheduled run uses --mode contract; the shipped contract must block."""
    rootfs = tmp_path / "rootfs"
    (rootfs / "usr/share/tunaos").mkdir(parents=True)
    (rootfs / "usr/share/wayland-sessions").mkdir(parents=True)
    base_file = tmp_path / "base.txt"
    base_file.write_text("\n".join(f"pkg-{i}" for i in range(20)), encoding="utf-8")
    (rootfs / "usr/share/tunaos/packages.json").write_text(
        json.dumps({"packages": [{"name": f"pkg-{i}"} for i in range(10)]}),
        encoding="utf-8",
    )
    rc = parity.main([
        "--variant", "marlin",
        "--desktop", "kde",
        "--image-root", str(rootfs),
        "--base-packages-file", str(base_file),
    ])
    assert rc == 1
