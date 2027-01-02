"""Hummingbird imports ffmpeg from Fedora's f44 dist-git branch (#1252).

Rawhide's ffmpeg is 9.x, a soname change. f44's has the sonames we serve, so it
can be rebuilt against glibc 2.43 without moving its consumers. Both import
paths of run-package-factory-cell.sh have to honour that.

mozc (#1668) stays on Rawhide, and the order builds the protobuf3-c it needs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"

sys.path.insert(0, str(ROOT / "scripts"))
import gap_engine  # noqa: E402

# A git that records which branch each package was cloned from.
FAKE_GIT = """\
#!/usr/bin/env bash
if [[ " $* " == *" rev-parse "* ]]; then echo 0123456789abcdef; exit 0; fi
while (($#)); do
    case $1 in
        --branch) branch=$2; shift ;;
        https://*) name=${1##*/}; name=${name%.git}; dest=$2; shift ;;
    esac
    shift
done
echo "$name $branch" >> "$CLONE_LOG"
mkdir -p "$dest"
printf 'Release: 1%%{?dist}\\n' > "$dest/$name.spec"
"""


@pytest.mark.parametrize("mode", [{"PACKAGES": "ffmpeg,flite"}, {"TIERS": "layer-07"}])
def test_the_cell_clones_ffmpeg_from_f44_and_the_rest_from_rawhide(tmp_path, mode):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("run-package-factory-cell.sh", "resolve-named-packages.py",
                 "import-fedora-distgit.py"):
        shutil.copy(ROOT / "scripts" / name, scripts)
    shutil.copy(ORDER, tmp_path / "order.yml")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for path, text in ((scripts / "build-chain.sh", "#!/usr/bin/env bash\n"),
                       (stubs / "git", FAKE_GIT)):
        path.write_text(text)
        path.chmod(0o755)

    env = {k: v for k, v in os.environ.items()
           if k not in ("TIERS", "PACKAGES", "CHAIN_PACKAGES_FILE", "CHAIN_SERVED_NVRS",
                        "GITHUB_OUTPUT")}
    env.update(
        CELL_ID="c", ENGINE="build-chain", TARGET="hummingbird", ARCHITECTURE="aarch64",
        IMAGE="i", MANIFEST="order.yml", MOCK_CONFIG="m", SOURCE_DATE_EPOCH="1",
        CLONE_LOG=str(tmp_path / "clones"),
        PATH=f"{stubs}:{Path(sys.executable).parent}:{os.environ['PATH']}", **mode)
    done = subprocess.run(["bash", "scripts/run-package-factory-cell.sh"], cwd=tmp_path,
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr

    cloned = dict(line.split() for line in (tmp_path / "clones").read_text().splitlines())
    assert cloned.pop("ffmpeg") == "f44"
    assert cloned and set(cloned.values()) == {"rawhide"}, cloned


def test_the_build_order_carries_exactly_the_declared_overrides():
    declared = yaml.safe_load(CATALOG.read_text())["distgit_branches"]
    assert declared == {"ffmpeg": "f44"}
    emitted = {entry["distgit"]: entry["distgit_branch"]
               for tier in yaml.safe_load(ORDER.read_text())["tiers"]
               for entry in tier["packages"] if "distgit_branch" in entry}
    assert emitted == declared


def test_regenerating_keeps_the_override(tmp_path):
    catalog = {
        "source_paths": ["src/deps"], "distgit_prefix": "src/hummingbird",
        "distgit_branches": {"ffmpeg": "f44", "early": "f43"}, "desktops": {},
        "build_with": {"ffmpeg": ["samba"], "early": ["samba"]},
        "bootstrap": [{"name": "bootstrap-00", "packages": [
            {"path": "src/hummingbird/early", "distgit": "early"}]}],
        "target": {"id": "hummingbird-20251124-x86_64", "r2_path": "hummingbird/x"},
    }
    report = {"measured_at": "now", "target_index": {"primary_sha256": "a"},
              "reference_index": {"primary_sha256": "b"}}
    out = tmp_path / "order.yml"
    gap_engine.emit_build_order(out, catalog, [["ffmpeg", "flite"]], [], report, tmp_path)
    entries = {e["distgit"]: e.get("distgit_branch")
               for t in yaml.safe_load(out.read_text())["tiers"] for e in t["packages"]}
    assert entries == {"early": "f43", "ffmpeg": "f44", "flite": None}
    needs = {e["distgit"]: e.get("build_with")
             for t in yaml.safe_load(out.read_text())["tiers"] for e in t["packages"]}
    assert needs == {"early": ["samba"], "ffmpeg": ["samba"], "flite": None}


def test_ffmpeg_is_built_with_samba_from_an_earlier_tier():
    """f44's ffmpeg BuildRequires smbclient, and no repository provides it:
    Fedora 44's samba needs ICU 77, so only our own build does."""
    order = yaml.safe_load(ORDER.read_text())
    where = {entry.get("distgit") or entry["path"].rsplit("/", 1)[-1]: (index, entry)
             for index, tier in enumerate(order["tiers"]) for entry in tier["packages"]}
    declared = yaml.safe_load(CATALOG.read_text())["build_with"]
    assert declared == {"ffmpeg": ["samba"], "gnome-initial-setup": ["malcontent"],
                        "mozc": ["protobuf3-c"], "protobuf3-c": ["protobuf3"],
                        "python-pydantic": ["rust-jiter0.19", "rust-speedate"],
                        "spirv-tools": ["spirv-headers"],
                        "vulkan-loader": ["vulkan-headers"], "enchant2": ["nuspell"]}
    emitted = {name: entry["build_with"] for name, (_, entry) in where.items()
               if "build_with" in entry}
    assert emitted == declared
    for name, needs in emitted.items():
        assert all(where[need][0] < where[name][0] for need in needs)


def test_mozc_is_built_from_rawhide_after_protobuf3_c():
    """Rawhide's mozc BuildRequires protobuf3-c and `protobuf-devel < 4`, and
    no repository has protobuf3-c (#1668).  It needs `protobuf < 4` itself, so
    protobuf3 comes first.  f44's mozc is no way out: its patches predate the
    abseil and protobuf that Hummingbird serves."""
    where = {entry.get("distgit"): (index, entry)
             for index, tier in enumerate(yaml.safe_load(ORDER.read_text())["tiers"])
             for entry in tier["packages"]}
    assert where["protobuf3"][0] < where["protobuf3-c"][0] < where["mozc"][0]
    assert "distgit_branch" not in where["mozc"][1]


def _setup_cell_fixture(tmp_path: Path) -> Path:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("run-package-factory-cell.sh", "resolve-named-packages.py",
                 "import-fedora-distgit.py"):
        shutil.copy(ROOT / "scripts" / name, scripts)
    shutil.copy(ORDER, tmp_path / "order.yml")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for path, text in ((scripts / "build-chain.sh", "#!/usr/bin/env bash\n"),
                       (stubs / "git", FAKE_GIT)):
        path.write_text(text)
        path.chmod(0o755)
    return stubs


def test_chain_packages_file_without_tiers_clones_only_listed_packages(tmp_path):
    stubs = _setup_cell_fixture(tmp_path)
    pkg_list = tmp_path / "owner-packages.txt"
    pkg_list.write_text("# owner closure\nsrc/hummingbird/ffmpeg\nsrc/hummingbird/flite\n")

    env = {k: v for k, v in os.environ.items()
           if k not in ("TIERS", "PACKAGES", "CHAIN_PACKAGES_FILE", "CHAIN_SERVED_NVRS",
                        "GITHUB_OUTPUT")}
    env.update(
        CELL_ID="c", ENGINE="build-chain", TARGET="hummingbird", ARCHITECTURE="aarch64",
        IMAGE="i", MANIFEST="order.yml", MOCK_CONFIG="m", SOURCE_DATE_EPOCH="1",
        CHAIN_PACKAGES_FILE=str(pkg_list),
        CLONE_LOG=str(tmp_path / "clones"),
        PATH=f"{stubs}:{Path(sys.executable).parent}:{os.environ['PATH']}",
    )
    done = subprocess.run(["bash", "scripts/run-package-factory-cell.sh"], cwd=tmp_path,
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr

    cloned = dict(line.split() for line in (tmp_path / "clones").read_text().splitlines())
    assert cloned == {"ffmpeg": "f44", "flite": "rawhide"}


def test_chain_packages_file_with_only_local_packages_clones_nothing(tmp_path):
    stubs = _setup_cell_fixture(tmp_path)
    pkg_list = tmp_path / "owner-packages.txt"
    pkg_list.write_text("src/hummingbird/gnome-user-share\n")

    env = {k: v for k, v in os.environ.items()
           if k not in ("TIERS", "PACKAGES", "CHAIN_PACKAGES_FILE", "CHAIN_SERVED_NVRS",
                        "GITHUB_OUTPUT")}
    env.update(
        CELL_ID="c", ENGINE="build-chain", TARGET="hummingbird", ARCHITECTURE="aarch64",
        IMAGE="i", MANIFEST="order.yml", MOCK_CONFIG="m", SOURCE_DATE_EPOCH="1",
        CHAIN_PACKAGES_FILE=str(pkg_list),
        CLONE_LOG=str(tmp_path / "clones"),
        PATH=f"{stubs}:{Path(sys.executable).parent}:{os.environ['PATH']}",
    )
    done = subprocess.run(["bash", "scripts/run-package-factory-cell.sh"], cwd=tmp_path,
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "clones").exists()


def test_regenerating_keeps_build_with_on_a_vendored_layer_package(tmp_path):
    (tmp_path / "src/hummingbird/vendored").mkdir(parents=True)
    catalog = {
        "source_paths": ["src/hummingbird"], "distgit_prefix": "src/hummingbird",
        "desktops": {}, "build_with": {"vendored": ["early"]},
        "bootstrap": [{"name": "bootstrap-00", "packages": [
            {"path": "src/hummingbird/early", "distgit": "early"}]}],
        "target": {"id": "hummingbird-20251124-x86_64", "r2_path": "hummingbird/x"},
    }
    report = {"measured_at": "now", "target_index": {"primary_sha256": "a"},
              "reference_index": {"primary_sha256": "b"}}
    out = tmp_path / "order.yml"
    gap_engine.emit_build_order(out, catalog, [["vendored"]], [], report, tmp_path)
    layer = [t for t in yaml.safe_load(out.read_text())["tiers"] if t["name"].startswith("layer-")]
    assert layer[0]["packages"] == [{"path": "src/hummingbird/vendored", "build_with": ["early"]}]
