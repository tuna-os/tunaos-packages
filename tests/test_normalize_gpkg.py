"""Two builds of one ebuild must leave the gentoo cell as the same bytes (#1186).

Portage ignores SOURCE_DATE_EPOCH: BUILD_TIME, every member of the gpkg
container and every file in it carry the wall clock. The fixture below writes
gpkgs with the layout portage.gpkg writes, differing in that clock and
(reverse) in the two orders Portage leaves to chance: the metadata files, in
directory order, and the Manifest's hashes, in the order of a Python set.
"""
from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "normalize-gpkg.py"
EPOCH = 1_700_000_000
OLD = 1_600_000_000  # a file whose mtime came from the source archive


def zstd(data: bytes, *args: str) -> bytes:
    return subprocess.run(["zstd", "-q", "-c", *args], input=data, check=True, stdout=subprocess.PIPE).stdout


def tar(entries, fmt=tarfile.USTAR_FORMAT) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=fmt) as archive:
        for name, mtime, data, attrs in entries:
            info = tarfile.TarInfo(name)
            info.mtime = mtime
            info.size = len(data)
            for key, value in attrs.items():
                setattr(info, key, value)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def write_gpkg(path: Path, clock: int, *, reverse=False, extra=(), fmt=tarfile.USTAR_FORMAT, long_name="") -> None:
    metadata = [
        ("metadata/BUILD_TIME", clock, f"{clock}\n".encode(), {}),
        ("metadata/PF", clock, b"demo-1\n", {}),
    ]
    image = [
        ("image", clock, b"", {"type": tarfile.DIRTYPE, "mode": 0o755}),
        ("image/demo", clock, b"binary", {"mode": 0o4755, "uid": 7, "gid": 8, "uname": "u", "gname": "g"}),
        ("image/hard", clock, b"", {"type": tarfile.LNKTYPE, "linkname": "image/demo"}),
        ("image/icon", OLD, b"icon", {}),
        ("image/soft", clock, b"", {"type": tarfile.SYMTYPE, "linkname": "demo"}),
    ]
    if long_name:
        image.append((long_name, clock, b"long", {}))
    members = [
        ("gpkg-1", b""),
        ("metadata.tar.zst", zstd(tar(metadata[::-1] if reverse else metadata))),
        ("image.tar.zst", zstd(tar(image, fmt))),
        *extra,
    ]
    hashes = [("BLAKE2B", hashlib.blake2b), ("SHA512", hashlib.sha512)]
    manifest = "".join(
        " ".join(["DATA", name, str(len(data)), *(
            f"{label} {hasher(data).hexdigest()}" for label, hasher in (hashes[::-1] if reverse else hashes)
        )]) + "\n"
        for name, data in members
    ).encode()
    members.append(("Manifest", manifest))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(tar([(f"demo-1/{name}", clock, data, {}) for name, data in members]))


def normalize(*paths: Path, epoch: int | None = EPOCH) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if key != "SOURCE_DATE_EPOCH"}
    if epoch is not None:
        env["SOURCE_DATE_EPOCH"] = str(epoch)
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, paths)], env=env, capture_output=True, text=True)


def read(path: Path) -> tuple[dict, dict, dict]:
    with tarfile.open(path) as container:
        outer = {info.name.split("/")[1]: (info, container.extractfile(info).read()) for info in container}
    inner = []
    for name in ("metadata.tar.zst", "image.tar.zst"):
        with tarfile.open(fileobj=io.BytesIO(zstd(outer[name][1], "-d"))) as archive:
            inner.append({
                info.name: (info, archive.extractfile(info).read() if info.isreg() else b"") for info in archive
            })
    return outer, *inner


def test_the_clock_and_chance_orders_do_not_reach_the_bytes(tmp_path):
    first, second = tmp_path / "a.gpkg.tar", tmp_path / "b.gpkg.tar"
    write_gpkg(first, EPOCH + 10)
    write_gpkg(second, EPOCH + 5000, reverse=True)
    assert first.read_bytes() != second.read_bytes()
    result = normalize(first, second)
    assert result.returncode == 0, result.stderr
    assert hashlib.sha256(first.read_bytes()).hexdigest() == hashlib.sha256(second.read_bytes()).hexdigest()


def test_the_package_is_otherwise_unchanged_and_its_manifest_holds(tmp_path):
    path = tmp_path / "a.gpkg.tar"
    write_gpkg(path, EPOCH + 10)
    before = read(path)[2]
    assert normalize(path).returncode == 0
    outer, metadata, image = read(path)

    assert list(outer) == ["gpkg-1", "metadata.tar.zst", "image.tar.zst", "Manifest"]
    assert metadata["metadata/BUILD_TIME"][1] == f"{EPOCH}\n".encode()
    assert metadata["metadata/PF"][1] == b"demo-1\n"
    assert {info.mtime for info, _ in [*outer.values(), *metadata.values()]} == {EPOCH}
    # Clamped, not overwritten: an mtime from the source archive is stable.
    assert {name: info.mtime for name, (info, _) in image.items()} == {
        name: OLD if name == "image/icon" else EPOCH for name in before
    }
    for name, (info, data) in before.items():
        after, after_data = image[name]
        assert after_data == data
        for field in ("type", "mode", "uid", "gid", "uname", "gname", "size", "linkname"):
            assert getattr(after, field) == getattr(info, field), (name, field)

    records = [line.split() for line in outer["Manifest"][1].decode().splitlines()]
    assert [record[1] for record in records] == ["gpkg-1", "metadata.tar.zst", "image.tar.zst"]
    for _, name, size, _, blake2b, _, sha512 in records:
        data = outer[name][1]
        assert (int(size), blake2b, sha512) == (
            len(data), hashlib.blake2b(data).hexdigest(), hashlib.sha512(data).hexdigest())


def test_gnu_format_images_keep_their_long_names(tmp_path):
    path = tmp_path / "a.gpkg.tar"
    long_name = "image/" + "n" * 180
    write_gpkg(path, EPOCH + 10, fmt=tarfile.GNU_FORMAT, long_name=long_name)
    result = normalize(path)
    assert result.returncode == 0, result.stderr
    assert read(path)[2][long_name][1] == b"long"


@pytest.mark.parametrize("member", ["image.tar.zst.sig", "surprise.tar.xz"])
def test_a_member_it_cannot_rewrite_fails_and_leaves_the_file(tmp_path, member):
    path = tmp_path / "a.gpkg.tar"
    write_gpkg(path, EPOCH + 10, extra=[(member, b"x")])
    before = path.read_bytes()
    result = normalize(path)
    assert result.returncode != 0
    assert member in result.stderr
    assert path.read_bytes() == before


def test_a_missing_epoch_fails(tmp_path):
    path = tmp_path / "a.gpkg.tar"
    write_gpkg(path, EPOCH + 10)
    result = normalize(path, epoch=None)
    assert result.returncode != 0
    assert "SOURCE_DATE_EPOCH" in result.stderr


def test_the_gentoo_cell_ships_the_same_bytes_from_two_builds(tmp_path):
    """Runs the cell script's own export step, on what two emerges left behind."""
    script = (ROOT / "scripts" / "gentoo-build-cell.sh").read_text(encoding="utf-8")
    export = script[script.index("find /work/binpkgs"):]
    shipped = []
    for clock in (EPOCH + 10, EPOCH + 5000):
        work = tmp_path / str(clock)
        write_gpkg(work / "binpkgs/gui-wm/demo/demo-1-1.gpkg.tar", clock, reverse=bool(shipped))
        (work / "artifacts").mkdir()
        body = export.replace("/work/", f"{work}/").replace("/scripts/", f"{ROOT}/scripts/")
        subprocess.run(["bash", "-euo", "pipefail", "-c", body], check=True,
                       env={**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)})
        shipped.append(hashlib.sha256((work / "artifacts/demo-1-1.gpkg.tar").read_bytes()).hexdigest())
    assert shipped[0] == shipped[1]


def test_the_normalizer_keys_and_selects_gpkg_cells():
    """It decides the artifact's bytes, so an edit must rebuild gpkg cells."""
    for script in ("tideforge-action-cache.py", "plan-package-factory.py"):
        source = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        assert '"scripts/normalize-gpkg.py"' in source, script
