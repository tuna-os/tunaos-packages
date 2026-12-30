"""Unit tests for scripts/check-upstream-shadowing.py.

Verifies target extraction, architecture derivation, and shadowing detection.
"""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_upstream_shadowing",
    ROOT / "scripts" / "check-upstream-shadowing.py",
)
assert SPEC and SPEC.loader
shadowing_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shadowing_mod)


def mock_compare_evr(evr1: str, evr2: str) -> int:
    if evr1 == evr2:
        return 0
    # Simple version string comparison for test mock
    parts1 = [int(p) if p.isdigit() else p for p in evr1.replace("-", ".").split(".")]
    parts2 = [int(p) if p.isdigit() else p for p in evr2.replace("-", ".").split(".")]
    if parts1 < parts2:
        return -1
    elif parts1 > parts2:
        return 1
    return 0


def test_arch_of_derives_architecture() -> None:
    assert shadowing_mod.arch_of("hummingbird/snapshot-x86_64") == "x86_64"
    assert shadowing_mod.arch_of("gnome/20260901-aarch64/") == "aarch64"
    assert shadowing_mod.arch_of("custom/path", override="arm64") == "arm64"
    with pytest.raises(ValueError, match="cannot derive an architecture"):
        shadowing_mod.arch_of("invalid/path/format")


def test_targets_to_check_filters_valid_targets() -> None:
    factory = {
        "targets": {
            "target1": {
                "r2_path": "t1/snap-x86_64",
                "gap_measurement": {"target_index": "http://example.com/repo/$arch"},
            },
            "target2": {
                "r2_path": "t2/snap-aarch64",
            },
            "target3": {
                "gap_measurement": {"target_index": "http://example.com/repo/$arch"},
            },
        }
    }
    targets = shadowing_mod.targets_to_check(factory)
    assert len(targets) == 1
    assert targets[0][0] == "target1"

    filtered = shadowing_mod.targets_to_check(factory, only="target1")
    assert len(filtered) == 1

    empty = shadowing_mod.targets_to_check(factory, only="target2")
    assert len(empty) == 0


def test_shadowed_detects_older_served_packages() -> None:
    served = {
        "sudo": {"evr": "1.9.15-1.fc43", "arch": "x86_64"},
        "bash": {"evr": "5.2.21-1.fc43", "arch": "x86_64"},
        "libxkbcommon": {"evr": "1.6.0-1.fc43", "arch": "x86_64"},
        "src-pkg": {"evr": "1.0-1", "arch": "src"},
    }
    upstream = {
        "sudo": {"evr": "1.9.17-1.fc43", "arch": "x86_64"},
        "bash": {"evr": "5.2.21-1.fc43", "arch": "x86_64"},
        "libxkbcommon": {"evr": "1.5.0-1.fc43", "arch": "x86_64"},
        "src-pkg": {"evr": "2.0-1", "arch": "src"},
    }

    result = shadowing_mod.shadowed(served, upstream, mock_compare_evr)
    assert len(result) == 1
    assert result[0]["package"] == "sudo"
    assert result[0]["served_evr"] == "1.9.15-1.fc43"
    assert result[0]["upstream_evr"] == "1.9.17-1.fc43"


def test_annotate_withdrawn_marks_recorded_entries() -> None:
    """A row matching manifests/withdrawn-packages.yaml by (name, served_evr)
    is marked withdrawn and does not count toward the unactioned total that
    fails the run (#525: "every scheduled drift run will stay red until the
    withdrawal happens")."""
    rows = [
        {"package": "sudo", "served_evr": "1.9.17-1.p2.fc43",
         "upstream_evr": "1.9.17-16.p2.hum1"},
        {"package": "bubblewrap", "served_evr": "0.11.2-2.1.fc43",
         "upstream_evr": "0.13.1-0.1.hum1"},
    ]
    withdrawn_by_target = {
        "hummingbird": [{"name": "sudo", "evr": "1.9.17-1.p2.fc43"}],
    }

    unactioned = shadowing_mod.annotate_withdrawn(
        rows, withdrawn_by_target, "hummingbird")

    assert rows[0]["withdrawn"] is True
    assert rows[1]["withdrawn"] is False
    assert unactioned == 1, "only the un-recorded row must count as unactioned"


def test_annotate_withdrawn_is_scoped_to_its_own_target() -> None:
    """hummingbird's withdrawals must not silence gnome50's shadowing, or a
    shared manifest file would let one target's decision hide another's
    unactioned case."""
    rows = [{"package": "sudo", "served_evr": "1.9.17-1.p2.fc43",
             "upstream_evr": "1.9.17-16.p2.hum1"}]
    withdrawn_by_target = {
        "hummingbird": [{"name": "sudo", "evr": "1.9.17-1.p2.fc43"}],
    }

    unactioned = shadowing_mod.annotate_withdrawn(
        rows, withdrawn_by_target, "gnome50")

    assert rows[0]["withdrawn"] is False
    assert unactioned == 1


def test_annotate_withdrawn_with_nothing_recorded() -> None:
    rows = [{"package": "sudo", "served_evr": "1.9.17-1.p2.fc43",
             "upstream_evr": "1.9.17-16.p2.hum1"}]

    assert shadowing_mod.annotate_withdrawn(rows, {}, "hummingbird") == 1
    assert rows[0]["withdrawn"] is False


def test_warn_only_summarizes_findings_but_fails_on_an_unreadable_index(
    tmp_path, monkeypatch
) -> None:
    """The scheduled run's contract: served indexes come from the GHCR shim,
    findings are shown without failing, and a target that could not be read
    is named and fails the run."""
    requested: list[str] = []

    def urlopen(request, timeout):
        requested.append(request.full_url)
        if "public-hummingbird" in request.full_url:
            raise OSError("boom")
        evr = "1" if request.full_url.startswith("http://127.0.0.1:8735/") else "2"
        if request.full_url.endswith("repomd.xml"):
            body = (
                '<repomd xmlns="http://linux.duke.edu/metadata/repo">'
                '<revision>1</revision><data type="primary">'
                f'<location href="repodata/{evr}-primary.xml"/></data></repomd>'
            )
        else:
            body = (
                '<metadata xmlns="http://linux.duke.edu/metadata/common">'
                '<package type="rpm"><name>sudo</name><arch>x86_64</arch>'
                f'<version epoch="0" ver="{evr}" rel="1"/></package></metadata>'
            )
        return io.BytesIO(body.encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: None)
    summary = tmp_path / "summary.md"
    report = tmp_path / "report.json"

    code = shadowing_mod.main([
        "--warn-only", "--cache", str(tmp_path / "cache"),
        "--report-json", str(report), "--summary", str(summary),
    ])

    assert code == 2
    assert any(u.startswith("http://127.0.0.1:8735/xfce/44-x86_64/") for u in requested)
    assert not any("repo.tunaos.org" in u for u in requested)
    text = summary.read_text()
    assert "| fedora | sudo | 0:1-1 | 0:2-1 | no |" in text
    assert "hummingbird: index could not be read" in text
    assert json.loads(report.read_text())["unreadable"] == ["hummingbird"]

    assert shadowing_mod.main([
        "--warn-only", "--target", "fedora", "--cache", str(tmp_path / "cache"),
    ]) == 0
