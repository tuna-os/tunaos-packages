#!/usr/bin/env python3
"""Rewrite unsigned gpkgs so that two builds of one ebuild are the same bytes.

Usage: SOURCE_DATE_EPOCH=<seconds> normalize-gpkg.py <file.gpkg.tar>...

Portage has no reproducible mode: it ignores SOURCE_DATE_EPOCH, writes
BUILD_TIME from the clock, and stamps the gpkg container's members, the
metadata files and the installed files with it (#1186). This rewrites exactly
those: BUILD_TIME and the archive's own mtimes become the epoch, installed
files newer than the epoch are clamped to it (as rpm does; older mtimes came
from the source archive), metadata files are sorted, since Portage lists them
in directory order, and the Manifest is recomputed with its hashes sorted,
since Portage writes them in the order of a Python set, random per process.

Runs in the gentoo stage3, so standard library and zstd only.
"""
from __future__ import annotations

import hashlib
import io
import os
import pathlib
import subprocess
import sys
import tarfile

MANIFEST_HASHES = {"BLAKE2B": hashlib.blake2b, "SHA512": hashlib.sha512}


def zstd(data: bytes, *args: str) -> bytes:
    return subprocess.run(
        ["zstd", "-q", "-c", *args], input=data, check=True, stdout=subprocess.PIPE
    ).stdout


def read_tar(data: bytes) -> list[tuple[tarfile.TarInfo, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        return [
            (info, archive.extractfile(info).read() if info.isreg() else b"") for info in archive
        ]


def write_tar(members: list[tuple[tarfile.TarInfo, bytes]], like: bytes) -> bytes:
    """Portage writes USTAR, or GNU when a name or size does not fit it."""
    gnu = like[257:265] == b"ustar  \0"
    out = io.BytesIO()
    with tarfile.open(
        fileobj=out, mode="w", format=tarfile.GNU_FORMAT if gnu else tarfile.USTAR_FORMAT
    ) as archive:
        for info, data in members:
            if info.pax_headers:
                raise ValueError(f"{info.name}: pax headers would be lost")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def normalize_metadata(data: bytes, epoch: int) -> bytes:
    members = []
    for info, content in sorted(read_tar(data), key=lambda member: member[0].name):
        info.mtime = epoch
        if info.name == "metadata/BUILD_TIME":
            content = f"{epoch}\n".encode()
        members.append((info, content))
    return write_tar(members, data)


def normalize_image(data: bytes, epoch: int) -> bytes:
    members = read_tar(data)
    for info, _ in members:
        info.mtime = min(info.mtime, epoch)
    return write_tar(members, data)


def manifest_line(record: str, contents: dict[str, bytes]) -> str:
    """Recompute one `DATA <name> <size> <hash> <digest>...` record."""
    fields = record.split()
    data = contents[fields[1]]
    line = [fields[0], fields[1], str(len(data))]
    for name in sorted(fields[3::2]):
        line += [name, MANIFEST_HASHES[name](data).hexdigest()]
    return " ".join(line) + "\n"


def normalize(data: bytes, epoch: int) -> bytes:
    contents: dict[str, bytes] = {}
    members = []
    # The Manifest is the container's last member, so every file it lists has
    # been rewritten by the time it is recomputed.
    for info, content in read_tar(data):
        name = os.path.basename(info.name)
        if name == "metadata.tar.zst":
            content = zstd(normalize_metadata(zstd(content, "-d", "--long=31"), epoch), "-T1")
        elif name == "image.tar.zst":
            content = zstd(normalize_image(zstd(content, "-d", "--long=31"), epoch), "-T1")
        elif name == "Manifest":
            content = "".join(
                manifest_line(record, contents) for record in content.decode().splitlines()
            ).encode()
        elif name != "gpkg-1":
            # A signature, or a compression this does not know.
            raise ValueError(f"cannot normalize member {info.name}")
        info.mtime = epoch
        contents[name] = content
        members.append((info, content))
    return write_tar(members, data)


def main() -> int:
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH") or 0)
    if epoch <= 0:
        raise SystemExit("normalize-gpkg: SOURCE_DATE_EPOCH must be a positive integer")
    if len(sys.argv) < 2:
        raise SystemExit("normalize-gpkg: no gpkg given")
    for path in map(pathlib.Path, sys.argv[1:]):
        try:
            data = normalize(path.read_bytes(), epoch)
        except ValueError as exc:
            raise SystemExit(f"normalize-gpkg: {path}: {exc}") from exc
        path.write_bytes(data)
        print(f"normalized {path.name} to {epoch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
