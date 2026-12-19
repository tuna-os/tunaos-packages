"""Regression tests for bootc-derived RPM buildroots with a dangling /root symlink.

bootc-derived images (such as eln-bootc) ship /root as a symlink to
/var/roothome, which does not exist in a plain build container. Without creating
the symlink target before running tools like go or cargo, cache initialization
fails with ``mkdir /root: file exists``.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "run-package-factory-cell.sh"


def dnf_rpm_script() -> str:
    text = RUNNER.read_text(encoding="utf-8")
    anchor = '    elif [[ $target == alma10 || $target == alma10-kitten ]]; then'
    else_start = text.index("    else\n      docker run", text.index(anchor))
    end = text.index("\n    fi\n", else_start)
    return text[else_start:end]


def extract_root_prologue(script_block: str) -> str:
    start = script_block.index("set -euo pipefail") + len("set -euo pipefail")
    end = script_block.index("dnf -y install rpm-build")
    return script_block[start:end]


def test_dnf_rpm_buildroot_guards_dangling_root_symlink_before_build() -> None:
    block = dnf_rpm_script()
    assert "if [[ -L /root && ! -e /root ]]; then" in block
    assert 'mkdir -p "$(readlink -m /root)"' in block
    assert block.index("if [[ -L /root && ! -e /root ]]; then") < block.index(
        "dnf -y install rpm-build"
    )
    assert block.index('mkdir -p "$(readlink -m /root)"') < block.index(
        "rpmbuild -ba"
    )


def test_dangling_root_symlink_guard_unblocks_cache_mkdir(tmp_path: Path) -> None:
    target = tmp_path / "var" / "roothome"
    root_link = tmp_path / "root"
    os.symlink(target, root_link)
    assert root_link.is_symlink()
    assert not root_link.exists()

    prologue = extract_root_prologue(dnf_rpm_script()).replace(
        "/root", str(root_link)
    )
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'{prologue}\nmkdir -p "{root_link}/.cache/go-build"'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert target.is_dir()
    assert (target / ".cache" / "go-build").is_dir()


def test_dangling_root_symlink_guard_preserves_existing_directory(tmp_path: Path) -> None:
    root_dir = tmp_path / "root"
    root_dir.mkdir()

    prologue = extract_root_prologue(dnf_rpm_script()).replace(
        "/root", str(root_dir)
    )
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'{prologue}\nmkdir -p "{root_dir}/.cache/cargo"'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (root_dir / ".cache" / "cargo").is_dir()
