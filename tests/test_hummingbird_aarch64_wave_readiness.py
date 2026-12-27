"""Regression checks for Hummingbird aarch64 publish & gate plumbing (#1252)."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tarfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs" / "hummingbird-installability-baseline.json"
REF = "oci://ghcr.io/projectbluefin/utah-packages@sha256:" + "9c" * 32


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


oci = _load("oci_repository", "oci_repository.py")
chk = _load("check_hummingbird_installability", "check-hummingbird-installability.py")
sys.path.insert(0, str(ROOT / "scripts"))
import gap_engine  # noqa: E402


def _repodata(base: pathlib.Path, pkg_name: str, arch: str) -> pathlib.Path:
    """Create a minimal local rpm-md repository with one package."""
    primary = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<metadata xmlns="http://linux.duke.edu/metadata/common" '
        'xmlns:rpm="http://linux.duke.edu/metadata/rpm" packages="1">'
        f'<package type="rpm"><name>{pkg_name}</name><arch>{arch}</arch>'
        '<version epoch="0" ver="1" rel="1"/>'
        f'<format><rpm:provides><rpm:entry name="{pkg_name}"/></rpm:provides></format>'
        '</package></metadata>\n'
    ).encode()
    gz = gzip.compress(primary)
    digest = hashlib.sha256(gz).hexdigest()
    (base / "repodata").mkdir(parents=True, exist_ok=True)
    href = f"repodata/{digest}-primary.xml.gz"
    (base / href).write_bytes(gz)
    (base / "repodata" / "repomd.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<repomd xmlns="http://linux.duke.edu/metadata/repo">'
        f'<revision>1</revision>'
        f'<data type="primary"><checksum type="sha256">{digest}</checksum>'
        f'<location href="{href}"/></data></repomd>\n',
        encoding="utf-8",
    )
    return base


def _oci_layer_for_gnome_shell() -> bytes:
    """Build a single-layer OCI tar.gz containing gnome-shell repodata."""
    primary = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<metadata xmlns="http://linux.duke.edu/metadata/common" '
        b'xmlns:rpm="http://linux.duke.edu/metadata/rpm" packages="1">'
        b'<package type="rpm"><name>gnome-shell</name><arch>x86_64</arch>'
        b'<version epoch="0" ver="51.0" rel="1.hum1"/>'
        b'<format><rpm:provides><rpm:entry name="gnome-shell"/></rpm:provides></format>'
        b'</package></metadata>\n'
    )
    gz = gzip.compress(primary)
    digest = hashlib.sha256(gz).hexdigest()
    href = f"repodata/{digest}-primary.xml.gz"
    repomd = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<repomd xmlns="http://linux.duke.edu/metadata/repo">'
        '<revision>1</revision>'
        f'<data type="primary"><checksum type="sha256">{digest}</checksum>'
        f'<location href="{href}"/></data></repomd>\n'
    ).encode()

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel, data in (("repository/repodata/repomd.xml", repomd), (f"repository/{href}", gz)):
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class _SingleArchAmd64Registry:
    """Fake registry serving a single-arch amd64 OCI manifest (utah-packages shape)."""

    def __init__(self, layer: bytes) -> None:
        self.layer = layer
        self.layer_fetched = False

    def __call__(self, request, timeout=0):
        url = request.full_url
        if "/token?" in url:
            return io.BytesIO(json.dumps({"token": "anon"}).encode())
        if "/manifests/" in url:
            return io.BytesIO(json.dumps({
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": {"digest": "sha256:" + "d" * 64, "size": 2},
                "layers": [{
                    "digest": "sha256:" + "c" * 64,
                    "mediaType": "application/vnd.oci.image.layer.v1.tar+gzip",
                }],
            }).encode())
        if url.endswith("/blobs/" + "sha256:" + "d" * 64):
            return io.BytesIO(json.dumps({"architecture": "amd64", "os": "linux"}).encode())
        if url.endswith("/blobs/" + "sha256:" + "c" * 64):
            self.layer_fetched = True
            return io.BytesIO(self.layer)
        raise AssertionError(f"unexpected fetch {url}")


def test_check_installability_excludes_single_arch_amd64_consumed_index_on_aarch64(
    tmp_path, monkeypatch
) -> None:
    """Running the installability checker/baseline writer for aarch64 must skip
    a single-arch amd64 consumed OCI index instead of resolving roots from it.
    """
    target_repo = _repodata(tmp_path / "target", "glibc", "aarch64")
    published_repo = _repodata(tmp_path / "published", "base-pkg", "aarch64")

    factory_path = tmp_path / "package-factory.yaml"
    factory_path.write_text(
        yaml.safe_dump({
            "targets": {
                "hummingbird": {
                    "published_index": {"aarch64": f"file://{published_repo}"},
                    "gap_measurement": {
                        "target_index": f"file://{target_repo}",
                        "consumed_indexes": [{"id": "utah-packages", "index": REF}],
                    },
                }
            }
        }),
        encoding="utf-8",
    )
    catalog_path = tmp_path / "hummingbird-desktops.yaml"
    catalog_path.write_text(
        yaml.safe_dump({
            "desktops": {
                "gnome": {
                    "required_packages": ["gnome-shell"],
                    "install_packages": ["gnome-shell"],
                }
            }
        }),
        encoding="utf-8",
    )
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps({
            "about": "test",
            "arches": {"x86_64": {"consumed_indexes": [{"id": "utah-packages"}], "desktops": {}}},
        }),
        encoding="utf-8",
    )

    registry = _SingleArchAmd64Registry(_oci_layer_for_gnome_shell())
    monkeypatch.setattr(oci, "urlopen", registry)
    monkeypatch.setattr(chk.gap, "_oci", lambda: oci)

    cache_dir = tmp_path / "cache"
    rc = chk.main([
        "--factory", str(factory_path),
        "--catalog", str(catalog_path),
        "--arch", "aarch64",
        "--baseline", str(baseline_path),
        "--cache", str(cache_dir),
        "--write-baseline",
    ])
    assert rc == 0
    assert not registry.layer_fetched, "amd64 layer must not be downloaded for aarch64"

    recorded = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert recorded["arches"]["x86_64"]["consumed_indexes"] == [{"id": "utah-packages"}]
    aarch64 = recorded["arches"]["aarch64"]
    assert aarch64["consumed_indexes"] == []
    assert aarch64["desktops"]["gnome"]["roots_absent"] == ["gnome-shell"]

    # Subsequent regression gate passes against the freshly written baseline.
    rc_gate = chk.main([
        "--factory", str(factory_path),
        "--catalog", str(catalog_path),
        "--arch", "aarch64",
        "--baseline", str(baseline_path),
        "--cache", str(cache_dir),
        "--fail-on-regression",
    ])
    assert rc_gate == 0


def test_committed_aarch64_baseline_excludes_x86_64_consumed_indexes() -> None:
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert baseline["arches"]["aarch64"]["consumed_indexes"] == []
    assert any(
        entry.get("id") == "utah-packages"
        for entry in baseline["arches"]["x86_64"]["consumed_indexes"]
    )


def test_xfsprogs_is_built_for_the_aarch64_base_image() -> None:
    """hummingbird:base hard-requires xfsprogs (bootc install execs mkfs.xfs) and
    the aarch64 index ships none. x86_64 already has it, so the x86_64-measured
    gap drops it; it must be a declared bootstrap build instead (#1252)."""
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    declared = [p["distgit"] for t in catalog["bootstrap"] for p in t["packages"] if "distgit" in p]
    assert "xfsprogs" in declared
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    built = [p.get("distgit") for t in order["tiers"] if t["name"].startswith("bootstrap") for p in t["packages"]]
    assert "xfsprogs" in built


def _tiers_of(path: str) -> list[str]:
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    return [t["name"] for t in order["tiers"] for p in t["packages"] if p.get("path") == path]


def test_deps_missing_under_target_packages_are_built_in_bootstrap_tiers() -> None:
    """kde and niri need these beneath packages Hummingbird already ships, where
    the gap measurement does not look: glx-utils (mesa-demos) and libts (tslib)
    for qt6-qtbase-gui, libpgm (openpgm) for zeromq, libnewt (newt) for
    NetworkManager-tui (#1308)."""
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    declared = [p.get("distgit") for t in catalog["bootstrap"] for p in t["packages"]]
    for name, tier in (("mesa-demos", "bootstrap-08"), ("newt", "bootstrap-08"),
                       ("openpgm", "bootstrap-07"), ("tslib", "bootstrap-08")):
        assert declared.count(name) == 1, name
        assert _tiers_of(f"src/hummingbird/{name}") == [tier], name


def test_malcontent_bootstrap_pass_is_declared_and_full_build_stays_in_layer_08() -> None:
    """bootstrap-06 holds the -Dui=disabled pass (libmalcontent-0.so.0 for base and
    flatpak, #1252); the full UI build stays in layer-08, built after its
    BuildRequires, with a strictly higher Release so it supersedes the bootstrap."""
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    declared = [p["path"] for t in catalog["bootstrap"] for p in t["packages"] if "path" in p]
    assert "src/hummingbird/malcontent-bootstrap" in declared
    assert "src/deps/malcontent" not in declared
    assert _tiers_of("src/hummingbird/malcontent-bootstrap") == ["bootstrap-06"]
    assert _tiers_of("src/deps/malcontent") == ["layer-08"]

    boot = (ROOT / "src/hummingbird/malcontent-bootstrap/malcontent-bootstrap.spec").read_text()
    full = (ROOT / "src/deps/malcontent/malcontent.spec").read_text()
    assert "-Dui=disabled" in boot and "-Dui=enabled" not in boot
    assert "-Dui=enabled" in full

    def rel(spec: str) -> int:
        m = re.search(r"^Release:\s*(\d+)", spec, re.M)
        assert m
        return int(m.group(1))

    assert re.search(r"^Name:\s*malcontent\s*$", boot, re.M)
    assert rel(boot) < rel(full)
    for ui in ("%package control", "%package ui-devel", "%package ui-libs", "libmalcontent-ui-1",
               "MalcontentControl.service", "pkgconfig(gtk4)", "pkgconfig(libadwaita-1)"):
        assert ui not in boot

    def brs(spec: str) -> set[str]:
        return set(re.findall(r"^BuildRequires:\s*(\S+)", spec, re.M))

    ui_brs = {"pkgconfig(gtk4)", "pkgconfig(libadwaita-1)", "pkgconfig(appstream)",
              "pkgconfig(flatpak)", "pkgconfig(gnome-desktop-4)"}
    assert (brs(full) - ui_brs) <= brs(boot)  # meson probes more than the UI libs
    assert not (brs(boot) & ui_brs)


def test_bootstrap_skip_guard_skips_when_a_higher_release_is_served(tmp_path) -> None:
    sources = ROOT / "scripts/lib/build-chain/sources.sh"
    spec = tmp_path / "malcontent-bootstrap.spec"
    spec.write_text("")
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    podman = fakebin / "podman"
    podman.write_text("#!/bin/sh\necho malcontent-0.14.0-3.bfin1\n")
    podman.chmod(0o755)

    def run(served: list[str], pkg: str = "malcontent-bootstrap") -> int:
        keys = " ".join(f"SERVED_NVRS_SET[{n}]=1;" for n in served)
        script = (
            f'set -u; source "{sources}"; declare -A SERVED_NVRS_SET=(); '
            f'LOCAL_REPO="{tmp_path}/none"; ALMA_CANDIDATE=false; BUILD_IMAGE=x; DIST=.bfin1; {keys} '
            f'check_package_exists {pkg} "{spec}"'
        )
        env = {"PATH": f"{fakebin}:{os.environ['PATH']}"}
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True).returncode

    assert run(["malcontent-0.14.0-4.bfin1"]) == 0   # higher release served: skip
    assert run(["malcontent-0.14.0-3.bfin1"]) == 0   # exact NVR: skip
    assert run(["malcontent-0.14.0-2.bfin1"]) == 1   # lower: build
    assert run(["malcontent-0.13.0-9.bfin1"]) == 1   # older version: build
    assert run(["other-0.14.0-9.bfin1"]) == 1        # different package: build
    assert run([]) == 1
    # Guard only applies to -bootstrap specs.
    assert run(["malcontent-0.14.0-4.bfin1"], pkg="malcontent") == 1


def test_gnome_initial_setup_is_built_after_the_full_malcontent() -> None:
    """A GNOME root the x86_64 measurement cannot list (utah-packages ships it
    there, not on aarch64, #1252). It needs gdm-devel and malcontent-ui, so it
    closes the order, and build_with names the full malcontent because the
    served aarch64 build is the -Dui=disabled bootstrap."""
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    path = "src/gnome-51/gnome-initial-setup"
    assert _tiers_of(path) == ["local-00"]
    entry = next(p for t in order["tiers"] for p in t["packages"] if p["path"] == path)
    assert entry.get("build_with") == ["malcontent"]
    names = [t["name"] for t in order["tiers"]]
    assert names.index("local-00") > names.index(_tiers_of("src/deps/malcontent")[0])


def test_regenerating_keeps_the_after_layers_packages(tmp_path) -> None:
    spec_dir = tmp_path / "src/deps/late"
    spec_dir.mkdir(parents=True)
    (spec_dir / "late.spec").write_text("")
    catalog = {
        "source_paths": ["src/deps"], "distgit_prefix": "src/hummingbird",
        "desktops": {}, "bootstrap": [],
        "after_layers": ["src/deps/late"], "build_with": {"late": ["early"]},
        "target": {"id": "hummingbird-20251124-x86_64", "r2_path": "hummingbird/x"},
    }
    report = {"measured_at": "now", "target_index": {"primary_sha256": "a"},
              "reference_index": {"primary_sha256": "b"}}
    out = tmp_path / "order.yml"
    gap_engine.emit_build_order(out, catalog, [["early"]], [], report, tmp_path)
    tiers = yaml.safe_load(out.read_text())["tiers"]
    assert [t["name"] for t in tiers] == ["layer-00", "local-00"]
    assert tiers[-1]["packages"] == [{"path": "src/deps/late", "build_with": ["early"]}]

    # Once the measurement lists it, its layer wins and it is not built twice.
    gap_engine.emit_build_order(out, catalog, [["early"], ["late"]], [], report, tmp_path)
    tiers = yaml.safe_load(out.read_text())["tiers"]
    assert [t["name"] for t in tiers] == ["layer-00", "layer-01"]
