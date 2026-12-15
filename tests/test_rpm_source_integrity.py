"""Build-chain source pins protect downloaded bytes, not just archive names."""

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "scripts/lib/build-chain/sources.sh"
RECORDER = ROOT / "scripts/record-source-hashes.sh"
ARCHIVE = "demo-1.tar.gz"
URL = f"https://example.invalid/download?version=1#/{ARCHIVE}"


def _pin(name, contents):
    return f"SHA512 ({name}) = {hashlib.sha512(contents).hexdigest()}\n"


@pytest.fixture
def package(tmp_path, monkeypatch):
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "demo.spec").write_text(f"Source0: {URL}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    spectool = bin_dir / "spectool"
    spectool.write_text(f'''#!/bin/bash
case "$1" in
    -l) cat "${{@: -1}}" ;;
    -g) printf %s "${{TEST_ARCHIVE:-archive bytes}}" > "$3/{ARCHIVE}" ;;
    *) exit 2 ;;
esac
''')
    curl = bin_dir / "curl"
    curl.write_text('''#!/bin/bash
while [[ "$1" != -o ]]; do shift; done
printf 'untrusted mirror bytes' > "$2"
''')
    for tool in (spectool, curl):
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.delenv("RPM_SOURCES_CACHE", raising=False)
    return pkg


def _stage(pkg):
    return subprocess.run(
        ["bash", "-eu", "-o", "pipefail", "-c", '''
            REPO_ROOT=$2
            WITH_CHECKS=true
            err() { printf '%s\\n' "$*" >&2; }
            source "$1"
            prepare_sources "$2/build" "$3/demo.spec" "$3"
        ''', "test", str(STAGING), str(pkg.parent), str(pkg)],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("stale_pin", [False, True])
def test_unrecorded_download_rejected(package, monkeypatch, stale_pin):
    cache = package.parent / "cache"
    cache.mkdir()
    (cache / "unrelated.tar.gz").touch()
    monkeypatch.setenv("RPM_SOURCES_CACHE", str(cache))
    if stale_pin:
        (package / "sources").write_text(_pin("demo-0.tar.gz", b"older archive"))
    result = _stage(package)
    assert result.returncode != 0
    assert f"{ARCHIVE} is missing a checksum line" in result.stderr
    assert not (package.parent / "build/SOURCES/demo-0.tar.gz").exists()
    assert not (package.parent / "build/SOURCES/unrelated.tar.gz").exists()


def test_wrong_checksum_rejected_even_after_lookaside_fallback(package):
    (package / "sources").write_text(_pin(ARCHIVE, b"expected bytes"))
    result = _stage(package)
    assert result.returncode != 0
    assert f"lookaside checksum mismatch for {ARCHIVE}" in result.stderr


def test_matching_checksum_allows_build(package):
    (package / "sources").write_text(_pin(ARCHIVE, b"archive bytes"))
    result = _stage(package)
    assert result.returncode == 0, result.stderr
    assert (package.parent / "build/SOURCES" / ARCHIVE).read_bytes() == b"archive bytes"


def test_tracked_copy_takes_precedence_over_download(package):
    (package / ARCHIVE).write_bytes(b"package-owned bytes")
    result = _stage(package)
    assert result.returncode == 0, result.stderr
    assert (package.parent / "build/SOURCES" / ARCHIVE).read_bytes() == b"package-owned bytes"


def test_recorder_refreshes_pin_without_losing_other_target_pin(package):
    other_target = _pin("demo-arm.tar.gz", b"arm archive")
    (package / "sources").write_text(_pin(ARCHIVE, b"old bytes") + other_target)
    result = subprocess.run(["bash", RECORDER, package], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (package / "sources").read_text() == other_target + _pin(ARCHIVE, b"archive bytes")


def test_build_order_packages_with_url_sources_have_metadata():
    missing = set()
    for manifest in (*ROOT.glob("build-order*.yml"), *(ROOT / ".copr").glob("build-order*.yml")):
        for tier in yaml.safe_load(manifest.read_text()).get("tiers") or []:
            for package in tier.get("packages") or []:
                if isinstance(package, str):
                    package = {"path": package}
                if not package.get("path"):
                    continue
                directory = ROOT / package["path"]
                if (directory / "sources").is_file():
                    continue
                if "spec_override" in package:
                    specs = (directory / package["spec_override"],)
                elif (directory / f"{directory.name}.spec").is_file():
                    specs = (directory / f"{directory.name}.spec",)
                else:
                    specs = tuple(directory.glob("*.spec"))
                for spec in specs:
                    for url in re.findall(r"^Source\d*:\s*(https?://\S+)", spec.read_text(), re.M):
                        name = url.split("#", 1)[-1].split("?", 1)[0].rsplit("/", 1)[-1]
                        if not (directory / name).is_file():
                            missing.add(str(spec.relative_to(ROOT)))
    assert not missing, "Missing sources metadata: " + ", ".join(sorted(missing))
