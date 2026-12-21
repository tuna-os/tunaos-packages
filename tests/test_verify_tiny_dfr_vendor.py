"""The vendor archive is checked against Cargo.lock and the crates.io crates, offline here."""

import gzip
import hashlib
import importlib.util
import io
import json
import tarfile
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-tiny-dfr-vendor.py"
spec = importlib.util.spec_from_file_location("verify_tiny_dfr_vendor", SCRIPT)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)

CONFIG = b'[source.crates-io]\nreplace-with = "vendored-sources"\n'
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def tarball(files, extra=()):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
        for member in extra:
            tar.addfile(member, io.BytesIO(b"\0" * member.size))
    return out.getvalue()


def member(name, kind=tarfile.REGTYPE, link=""):
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, link
    return info


def checksum_json(files, package):
    return json.dumps(
        {"files": {name: sha256(data) for name, data in files.items()}, "package": package}
    ).encode()


@pytest.fixture
def vendor(tmp_path):
    """Two crates, one with build metadata in its version, vendored without changes."""
    state = SimpleNamespace(crates={}, lock={}, trees={}, extra=[], config=CONFIG, suffix=b"",
                            local='[[package]]\nname = "tiny-dfr"\nversion = "0.3.7"\n')
    for name, version, directory in (("alpha", "1.0.0", "alpha"),
                                     ("beta", "0.2.0+meta", "beta-0.2.0")):
        files = {
            "Cargo.toml": f'[package]\nname = "{name}"\nversion = "{version}"\n'.encode(),
            "src/lib.rs": f"// {name}\n".encode(),
            ".gitignore": b"/target\n",
        }
        crate = gzip.compress(tarball({f"{name}-{version}/{k}": v for k, v in files.items()}))
        state.crates[name, version] = crate
        state.lock[name, version] = sha256(crate)
        state.trees[directory] = files | {".cargo-checksum.json": checksum_json(files, sha256(crate))}

    def rewrite(directory, change):
        """Change the vendored files and regenerate .cargo-checksum.json to agree with them."""
        tree = state.trees[directory]
        package = json.loads(tree.pop(".cargo-checksum.json"))["package"]
        change(tree)
        tree[".cargo-checksum.json"] = checksum_json(tree, package)

    def run():
        files = {".cargo/config.toml": state.config}
        for directory, tree in state.trees.items():
            files |= {f"vendor/{directory}/{name}": data for name, data in tree.items()}
        lock = state.local + "".join(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
            f'source = "{REGISTRY}"\nchecksum = "{checksum}"\n'
            for (name, version), checksum in state.lock.items())
        paths = [tmp_path / name for name in ("vendor.tar.gz", "Cargo.lock", "vendor-config.toml")]
        contents = (gzip.compress(tarball(files, state.extra) + state.suffix), lock.encode(), CONFIG)
        for path, data in zip(paths, contents, strict=True):
            path.write_bytes(data)
        return verifier.main([str(path) for path in paths], fetch=state.fetch)

    state.fetch = lambda name, version: state.crates[name, version]
    state.rewrite, state.run = rewrite, run
    return state


def test_unchanged_crates_pass(vendor):
    vendor.extra.append(member("vendor/alpha/src", tarfile.DIRTYPE))
    assert vendor.run() == 0


def test_omitted_gitignore_passes(vendor):
    vendor.rewrite("alpha", lambda tree: tree.pop(".gitignore"))
    assert vendor.run() == 0


@pytest.mark.parametrize("change, message", [
    (lambda tree: tree.update({"src/lib.rs": b"evil"}), "alpha 1.0.0: src/lib.rs differs"),
    (lambda tree: tree.update({"build.rs": b"evil"}), "alpha 1.0.0: build.rs is not in the crate"),
    (lambda tree: tree.pop("src/lib.rs"), "alpha 1.0.0: src/lib.rs is missing"),
])
def test_content_that_differs_from_the_crate_fails(vendor, capsys, change, message):
    vendor.rewrite("alpha", change)
    assert vendor.run() == 1
    assert message in capsys.readouterr().err


def test_file_that_disagrees_with_the_checksum_file_fails(vendor, capsys):
    vendor.trees["alpha"]["src/lib.rs"] = b"evil"
    assert vendor.run() == 1
    assert "vendor/alpha: .cargo-checksum.json disagrees on src/lib.rs" in capsys.readouterr().err


def test_missing_checksum_file_fails(vendor, capsys):
    del vendor.trees["alpha"][".cargo-checksum.json"]
    assert vendor.run() == 1
    assert "vendor/alpha: unusable .cargo-checksum.json" in capsys.readouterr().err


def test_missing_crate_fails(vendor, capsys):
    del vendor.trees["alpha"]
    assert vendor.run() == 1
    assert "alpha 1.0.0: locked but not vendored" in capsys.readouterr().err


def test_extra_crate_fails(vendor, capsys):
    del vendor.lock["alpha", "1.0.0"]
    assert vendor.run() == 1
    assert "vendor/alpha: alpha 1.0.0 is not in Cargo.lock" in capsys.readouterr().err


def test_crate_vendored_twice_fails(vendor, capsys):
    vendor.trees["alpha-again"] = vendor.trees["alpha"]
    assert vendor.run() == 1
    assert "vendor/alpha-again: alpha 1.0.0 is vendored twice" in capsys.readouterr().err


def test_directory_without_a_manifest_fails(vendor, capsys):
    vendor.extra.append(member("vendor/stray", tarfile.DIRTYPE))
    assert vendor.run() == 1
    assert "vendor/stray: unusable Cargo.toml" in capsys.readouterr().err


def test_wrong_lock_checksum_fails(vendor, capsys):
    vendor.lock["alpha", "1.0.0"] = "0" * 64
    assert vendor.run() == 1
    assert "vendor/alpha: .cargo-checksum.json package differs from Cargo.lock" in (
        capsys.readouterr().err)


def test_downloaded_crate_that_differs_from_the_lock_fails(vendor, capsys):
    vendor.crates["alpha", "1.0.0"] += b"x"
    assert vendor.run() == 1
    assert "alpha 1.0.0: downloaded crate SHA-256 differs from Cargo.lock" in capsys.readouterr().err


@pytest.mark.parametrize("package", [
    'source = "git+https://example.com/x#abc"\n',
    'source = "registry+https://example.com/index"\nchecksum = "00"\n',
    f'source = "{REGISTRY}"\n',
])
def test_lock_package_outside_crates_io_fails(vendor, capsys, package):
    vendor.local += '[[package]]\nname = "gamma"\nversion = "1.0.0"\n' + package
    assert vendor.run() == 1
    assert "gamma 1.0.0: " in capsys.readouterr().err


@pytest.mark.parametrize("info", [
    member("vendor/alpha/link", tarfile.SYMTYPE, "/etc/passwd"),
    member("vendor/alpha/link", tarfile.LNKTYPE, "vendor/alpha/Cargo.toml"),
    member("vendor/alpha/device", tarfile.CHRTYPE),
    member("vendor/../escape"),
    member("../escape"),
    member("/vendor/absolute"),
    member("vendor//alpha/doubled"),
    member("src/main.rs"),
    member("vendor"),
    member("vendor/loose"),
    member(".cargo/credentials.toml"),
    member("vendor/alpha/Cargo.toml"),
], ids=lambda info: f"{info.name}-{info.type.decode()}")
def test_unsafe_or_unexpected_member_fails(vendor, capsys, info):
    vendor.extra.append(info)
    assert vendor.run() == 1
    assert info.name in capsys.readouterr().err


def test_data_after_the_archive_fails(vendor, capsys):
    vendor.suffix = tarball({"src/main.rs": b"evil"})
    assert vendor.run() == 1
    assert "data after the end of the archive" in capsys.readouterr().err


def test_changed_cargo_config_fails(vendor, capsys):
    vendor.config += b'[build]\nrustc-wrapper = "evil"\n'
    assert vendor.run() == 1
    assert ".cargo/config.toml differs from the pinned vendor-config.toml" in capsys.readouterr().err


def test_fetch_retries_and_uses_the_crates_io_url(monkeypatch):
    calls = []

    def urlopen(request, timeout):
        calls.append((request.full_url, timeout, request.get_header("User-agent")))
        if len(calls) == 1:
            raise urllib.error.URLError("reset")
        return io.BytesIO(b"crate")

    monkeypatch.setattr(verifier.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(verifier.time, "sleep", lambda seconds: None)
    assert verifier.fetch_crate("wasi", "0.11.0+x") == b"crate"
    url, timeout, agent = calls[1]
    assert url == "https://static.crates.io/crates/wasi/wasi-0.11.0%2Bx.crate"
    assert timeout and "tuna" not in agent.lower()


def test_fetch_failure_names_the_crate(vendor, monkeypatch, capsys):
    def urlopen(request, timeout):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(verifier.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(verifier.time, "sleep", lambda seconds: None)
    vendor.fetch = verifier.fetch_crate
    assert vendor.run() == 1
    assert "alpha 1.0.0: download failed" in capsys.readouterr().err
