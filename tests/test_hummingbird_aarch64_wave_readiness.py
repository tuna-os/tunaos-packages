"""Regression checks for Hummingbird aarch64 publish & gate plumbing (#1252)."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import pathlib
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


def test_malcontent_is_a_declared_bootstrap_tier_built_once() -> None:
    """hummingbird:base and flatpak need libmalcontent-0.so.0 on aarch64. It is
    declared as its own bootstrap tier so a tiers-limited leg can publish it with
    xfsprogs without queueing the rest of layer-08 (#1252)."""
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    declared = [p["path"] for t in catalog["bootstrap"] for p in t["packages"] if "path" in p]
    assert "src/deps/malcontent" in declared
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    tiers = [
        t["name"]
        for t in order["tiers"]
        for p in t["packages"]
        if p.get("path") == "src/deps/malcontent"
    ]
    assert tiers == ["bootstrap-06"]
