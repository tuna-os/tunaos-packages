#!/usr/bin/env python3
"""Verify a cargo vendor archive against the pinned Cargo.lock and crates.io.

The archive bytes depend on the cargo, tar and gzip that made it, so they are
not pinned. Its content is: every vendored file must be byte-identical to the
same file in the crates.io crate whose SHA-256 is in Cargo.lock.

Usage: verify-tiny-dfr-vendor.py ARCHIVE CARGO_LOCK VENDOR_CONFIG
Exit 1 and name each offending crate or file when any check fails.
"""
import argparse
import gzip
import hashlib
import http.client
import io
import json
import posixpath
import sys
import tarfile
import time
import tomllib
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
CRATE_URL = "https://static.crates.io/crates/{name}/{name}-{version}.crate"
USER_AGENT = "cargo-vendor-verifier/1.0"
DOWNLOAD_ATTEMPTS = 4
DOWNLOAD_TIMEOUT_SECONDS = 60
WORKERS = 8
CHECKSUM_FILE = ".cargo-checksum.json"
CONFIG_FILE = ".cargo/config.toml"
# cargo versions differ in which of these they copy into vendor/.
OMITTABLE = {".gitignore", ".gitattributes", ".cargo-ok", ".cargo_vcs_info.json", "Cargo.toml.orig"}


class VendorError(Exception):
    """One or more problems, each naming a crate or file."""

    def __init__(self, *problems):
        super().__init__(*problems)
        self.problems = problems


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def fetch_crate(name, version):
    url = CRATE_URL.format(name=urllib.parse.quote(name), version=urllib.parse.quote(version))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(DOWNLOAD_ATTEMPTS):
        if attempt:
            time.sleep(2**attempt)
        try:
            with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
                return response.read()
        except (OSError, http.client.HTTPException) as exc:
            error = exc
    raise VendorError(f"{name} {version}: download failed: {error}")


def read_archive(path):
    """Return ({file name: bytes}, {directory name}) without extracting anything."""
    data = gzip.decompress(path.read_bytes())
    files, directories, seen, problems = {}, set(), set(), []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for member in tar:
            name = member.name
            root, _, rest = name.partition("/")
            if name in seen:
                problems.append(f"{name}: duplicate archive member")
            elif posixpath.normpath(name) != name or root not in ("vendor", ".cargo"):
                problems.append(f"{name}: unsafe path or outside vendor/ and .cargo/")
            elif member.isdir():
                directories.add(name)
            elif member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.issparse():
                problems.append(f"{name}: not a regular file or directory")
            elif name != CONFIG_FILE and (root != "vendor" or "/" not in rest):
                problems.append(f"{name}: unexpected file")
            else:
                files[name] = tar.extractfile(member).read()
            seen.add(name)
        # tarfile stops at the first bad header; another tar could read on.
        if data[tar.offset:].strip(b"\0"):
            problems.append(f"{path.name}: data after the end of the archive")
    if problems:
        raise VendorError(*problems)
    return files, directories


def locked_crates(lock):
    """Return {(name, version): checksum}; every sourced package must be from crates.io."""
    crates, problems = {}, []
    for package in tomllib.loads(lock.decode())["package"]:
        key = package["name"], package["version"]
        source, checksum = package.get("source"), package.get("checksum")
        if source is None and checksum is None:
            continue  # the workspace's own package
        if source != REGISTRY or checksum is None:
            problems.append(f"{' '.join(key)}: not a checksummed crates.io package: {source}")
        crates[key] = checksum
    if problems:
        raise VendorError(*problems)
    return crates


def vendored_crates(files, directories, locked):
    """Return {(name, version): files} after checking each directory against Cargo.lock."""
    trees = {name.split("/")[1]: {} for name in directories if name.startswith("vendor/")}
    for name, data in files.items():
        if name != CONFIG_FILE:
            _, directory, path = name.split("/", 2)
            trees.setdefault(directory, {})[path] = data
    crates, problems = {}, []
    for directory, tree in sorted(trees.items()):
        where = f"vendor/{directory}"
        try:
            package = tomllib.loads(tree["Cargo.toml"].decode())["package"]
            key = package["name"], package["version"]
            label = f"{key[0]} {key[1]}"
            known = key in locked
        except (KeyError, TypeError, ValueError) as exc:
            problems.append(f"{where}: unusable Cargo.toml: {exc!r}")
            continue
        if not known:
            problems.append(f"{where}: {label} is not in Cargo.lock")
            continue
        if key in crates:
            problems.append(f"{where}: {label} is vendored twice")
            continue
        crates[key] = tree
        try:
            record = json.loads(tree.pop(CHECKSUM_FILE))
            checksum, listed = record["package"], dict(record["files"])
        except (KeyError, TypeError, ValueError) as exc:
            problems.append(f"{where}: unusable {CHECKSUM_FILE}: {exc!r}")
            continue
        if checksum != locked[key]:
            problems.append(f"{where}: {CHECKSUM_FILE} package differs from Cargo.lock")
        actual = {path: sha256(data) for path, data in tree.items()}
        problems += [f"{where}: {CHECKSUM_FILE} disagrees on {path}"
                     for path in sorted(actual.keys() | listed.keys())
                     if actual.get(path) != listed.get(path)]
    problems += [f"{name} {version}: locked but not vendored"
                 for name, version in sorted(locked.keys() - crates.keys())]
    if problems:
        raise VendorError(*problems)
    return crates


def check_crate(key, tree, checksum, fetch):
    """Return the problems found when comparing one vendored crate with crates.io."""
    label = f"{key[0]} {key[1]}"
    try:
        crate = fetch(*key)
    except VendorError as exc:
        return list(exc.problems)
    if sha256(crate) != checksum:
        return [f"{label}: downloaded crate SHA-256 differs from Cargo.lock"]
    prefix = f"{key[0]}-{key[1]}/"
    with tarfile.open(fileobj=io.BytesIO(crate), mode="r:gz") as tar:
        original = {member.name.removeprefix(prefix): tar.extractfile(member).read()
                    for member in tar if member.isreg() and member.name.startswith(prefix)}
    problems = []
    for path, data in sorted(tree.items()):
        if path not in original:
            problems.append(f"{label}: {path} is not in the crate")
        elif data != original[path]:
            problems.append(f"{label}: {path} differs from the crate")
    problems += [f"{label}: {path} is missing from vendor"
                 for path in sorted(original.keys() - tree.keys())
                 if posixpath.basename(path) not in OMITTABLE]
    return problems


def verify(archive, lock, config, fetch=fetch_crate):
    """Raise VendorError unless the archive holds exactly the locked crates; return their count."""
    files, directories = read_archive(archive)
    if files.get(CONFIG_FILE) != config.read_bytes():
        raise VendorError(f"{CONFIG_FILE} differs from the pinned {config.name}")
    locked = locked_crates(lock.read_bytes())
    crates = vendored_crates(files, directories, locked)
    with ThreadPoolExecutor(WORKERS) as pool:
        results = pool.map(lambda key: check_crate(key, crates[key], locked[key], fetch), crates)
        problems = [problem for result in results for problem in result]
    if problems:
        raise VendorError(*problems)
    return len(crates)


def main(argv=None, fetch=fetch_crate):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archive", type=Path)
    parser.add_argument("lock", type=Path)
    parser.add_argument("config", type=Path)
    args = parser.parse_args(argv)
    try:
        count = verify(args.archive, args.lock, args.config, fetch)
    except VendorError as exc:
        for problem in exc.problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    except (OSError, EOFError, zlib.error, tarfile.TarError) as exc:
        print(f"error: {args.archive.name}: unreadable input: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {count} vendored crates against Cargo.lock and crates.io.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
