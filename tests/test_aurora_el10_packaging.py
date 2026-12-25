"""Aurora Silicon EL10 aarch64 packaging invariants."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging" / "aurora"
UPSTREAM = yaml.safe_load((PACKAGING / "upstream.yaml").read_text(encoding="utf-8"))
ORDER = yaml.safe_load((ROOT / "build-order-aurora-aarch64.yml").read_text(encoding="utf-8"))


def spec_text(name: str) -> str:
    return (ROOT / "src" / "aurora" / name / f"{name}.spec").read_text(encoding="utf-8")


def test_the_recipes_are_pinned_to_one_commit() -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", UPSTREAM["commit"])


def test_the_build_order_builds_every_imported_package() -> None:
    built = {p["path"] for tier in ORDER["tiers"] for p in tier["packages"]}
    imported = {f"src/aurora/{name}" for name in UPSTREAM["packages"]}
    ours = {f"src/aurora-deps/{p.name}" for p in (ROOT / "src" / "aurora-deps").iterdir()}
    assert built == imported | ours


def test_mesa_builds_after_the_translator_it_needs() -> None:
    tiers = [{p["path"] for p in tier["packages"]} for tier in ORDER["tiers"]]
    translator = next(i for i, t in enumerate(tiers) if "src/aurora-deps/spirv-llvm-translator" in t)
    mesa = next(i for i, t in enumerate(tiers) if "src/aurora/mesa-aurora" in t)
    assert translator < mesa


@pytest.mark.parametrize("patch", sorted(PACKAGING.glob("*.patch")), ids=lambda p: p.stem)
def test_the_committed_spec_carries_its_el10_patch(patch: Path, tmp_path: Path) -> None:
    """src/aurora/ is generated; a patch that no longer reverses means a hand edit."""
    spec = tmp_path / f"{patch.stem}.spec"
    spec.write_text(spec_text(patch.stem), encoding="utf-8")
    subprocess.run(
        ["patch", "--reverse", "--force", "--quiet", "--no-backup-if-mismatch", str(spec), str(patch)],
        check=True,
    )


@pytest.mark.parametrize("name", sorted(UPSTREAM["packages"]))
def test_every_fetched_source_has_a_recorded_digest(name: str) -> None:
    """The build root has no network, so nothing may arrive outside `sources`."""
    fetched = set()
    for value in re.findall(r"^(?:Source|Patch)\d*:\s*(\S+://\S+)$", spec_text(name), re.M):
        # pipewire's snapshot Source0 sits in an inactive %if branch.
        if "%{shortcommit}" not in value.rsplit("/", 1)[-1]:
            fetched.add(value.rsplit("/", 1)[-1])
    sources = ROOT / "src" / "aurora" / name / "sources"
    recorded = set(re.findall(r"^SHA512 \((.+)\) = [0-9a-f]{128}$",
                              sources.read_text(encoding="utf-8") if sources.exists() else "", re.M))
    assert fetched == recorded


def test_the_kernel_pulls_in_the_audio_stack_that_is_built() -> None:
    spec = spec_text("kernel-aurora")
    assert "\nRequires: aurora-audio >= 4.1-12\n" in spec
    assert "--archive %{SOURCE8}" in spec


def test_pipewire_builds_the_filter_chain_the_speaker_stack_needs() -> None:
    rhel = spec_text("pipewire").split("# Features disabled for RHEL\n", 1)[1].split("\n%else\n")[0]
    assert "\n%bcond_without lv2\n" in rhel


def test_depmod_output_is_shipped_but_its_mtime_is_not_verified() -> None:
    """kernel-install reruns depmod, and the cell's `rpm -V` failed on the timestamps."""
    spec = spec_text("kernel-aurora")
    assert "@%%verify(not mtime) &@' metadata.files\n" in spec


def test_the_cell_publishes_to_a_routed_prefix_it_owns() -> None:
    cells = yaml.safe_load((ROOT / "manifests" / "package-builds.yaml").read_text())["native_builds"]
    mine = next(c for c in cells if c["id"] == "aurora-el10-aarch64")
    assert [c["id"] for c in cells if c.get("r2_path") == mine["r2_path"]] == [mine["id"]]
    routes = (ROOT / "workers" / "wrangler.toml").read_text()
    assert f'"{mine["r2_path"]}/": "tuna-os/tunaos-repo/aurora-10-stream-aarch64:current"' in routes


@pytest.mark.parametrize("name", sorted(UPSTREAM["packages"]))
def test_every_local_source_reaches_the_build(name: str) -> None:
    """build-chain.sh does not copy *.md, specs, `sources` or `changelog` to SOURCES."""
    directory = ROOT / "src" / "aurora" / name
    for value in re.findall(r"^(?:Source|Patch)\d*:\s*([^\s:]+)$", spec_text(name), re.M):
        if "%" in value:
            continue
        assert not value.endswith(".md"), value
        assert (directory / value).is_file(), value
