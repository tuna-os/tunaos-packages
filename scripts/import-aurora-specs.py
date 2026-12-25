#!/usr/bin/env python3
"""Regenerate src/aurora/ from the pinned Aurora Silicon Fedora recipes.

packaging/aurora/upstream.yaml names the fedora-aurora commit and the packages.
For each one this copies the recipe, turns its archive Sources into pinned URLs
taken from that commit's sources.json, adds the crates of its Cargo.lock files as
Sources (the build root has no network), applies the EL10 patch
packaging/aurora/<name>.patch and records every fetched file in `sources`.

    python3 scripts/import-aurora-specs.py [--cache DIR] [package ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging" / "aurora"
CRATE_SOURCE_BASE = 900


def fetch(cache: Path, name: str, url: str, sha256: str | None) -> Path:
    path = cache / name
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "tunaos-packages"})
        partial = path.with_name(path.name + ".part")
        with urllib.request.urlopen(request, timeout=600) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
        partial.rename(path)
    if sha256 is not None and digest(path, "sha256") != sha256:
        sys.exit(f"{name}: SHA-256 of {url} is not the pinned {sha256}")
    return path


def digest(path: Path, algorithm: str) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, algorithm).hexdigest()


def archive_member(archive: Path, member: str) -> bytes:
    """A file of a source archive, addressed below its top directory."""
    with tarfile.open(archive) as tar:
        for info in tar:
            if info.name.split("/", 1)[-1] == member and info.isfile():
                return tar.extractfile(info).read()
    sys.exit(f"{archive.name}: no {member}")


def upstream_sources(checkout: Path, package: str) -> dict[str, dict]:
    """File name a recipe uses -> {url, sha256}, plus the record key of each."""
    records = json.loads((checkout / "sources.json").read_text())
    record = records.get(package)
    if record is None:
        return {}
    out = {}
    for key, entry in [(package, record), *record.get("extra_sources", {}).items()]:
        name = entry.get("archive_file") or f"{key}-{entry['commit']}.tar.gz"
        out[name] = {"url": entry["source_url"], "sha256": entry["sha256"], "key": key}
    return out


def expand_globals(text: str, value: str) -> str:
    pins = dict(re.findall(r"^%global (\w+) (\S+)$", text, re.M))
    for tag in ("name", "version"):
        found = re.search(rf"^{tag}:\s*(\S+)$", text, re.M | re.I)
        if found:
            pins.setdefault(tag, found[1])
    for _ in range(3):
        value = re.sub(r"%\{(\w+)\}", lambda m: pins.get(m[1], m[0]), value)
    return value


def crate_entries(lock_bytes: bytes) -> dict[tuple[str, str], tuple]:
    entries = {}
    for package in tomllib.loads(lock_bytes.decode())["package"]:
        source = package.get("source", "")
        name, version = package["name"], package["version"]
        if source.startswith("registry+"):
            entries[name, version] = ("registry", package["checksum"])
        elif source.startswith("git+"):
            url, rev = re.fullmatch(r"git\+(.+?)\?rev=([0-9a-f]{40})#\2", source).groups()
            entries[name, version] = ("git", url, rev)
        elif source:
            sys.exit(f"unsupported crate source {source}")
    return entries


def import_package(name: str, options: dict, checkout: Path, cache: Path) -> None:
    recipe = checkout / "packages" / name
    target = ROOT / "src" / "aurora" / name
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for path in sorted(recipe.iterdir()):
        # distgit/f45 overlays are selected per package, not copied wholesale.
        if path.is_file():
            shutil.copy2(path, target / path.name)

    spec_path = target / f"{name}.spec"
    spec = spec_path.read_text()
    archives = upstream_sources(checkout, name)
    for extra in options.get("extra_sources", []):
        archives[extra["name"]] = {
            "url": extra["url"],
            "sha256": extra["sha256"],
            "key": extra["name"],
        }

    fetched: dict[str, Path] = {}

    def source_line(match: re.Match) -> str:
        file_name = expand_globals(spec, match[2])
        if "://" in file_name:
            file_name = file_name.rsplit("/", 1)[-1]
        entry = archives.get(file_name)
        if entry is None:
            # build-chain.sh leaves *.md out of SOURCES, so a recipe's own
            # README listed as a Source needs another name.
            if file_name.endswith(".md") and (target / file_name).is_file():
                (target / file_name).rename(target / f"{file_name}.src")
                return f"{match[1]}{file_name}.src"
            return match[0]
        fetched[file_name] = fetch(cache, file_name, entry["url"], entry["sha256"])
        return f"{match[1]}{entry['url']}#/{file_name}"

    spec = re.sub(r"^((?:Source|Patch)\d*:\s*)(\S+)$", source_line, spec, flags=re.M)

    by_key = {entry["key"]: file_name for file_name, entry in archives.items()}
    crates: dict[tuple[str, str], tuple] = {}
    for reference in options.get("cargo_locks", []):
        archive_name, member = reference.split(":", 1)
        file_name = by_key.get(archive_name, archive_name)
        entry = archives[file_name]
        archive = fetch(cache, file_name, entry["url"], entry["sha256"])
        crates.update(crate_entries(archive_member(archive, member)))

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / spec_path.name
        work.write_text(spec)
        patch = PACKAGING / f"{name}.patch"
        if patch.exists():
            subprocess.run(
                ["patch", "--quiet", "--fuzz=0", "--no-backup-if-mismatch", str(work), str(patch)],
                check=True,
            )
        spec = work.read_text()

    # Extra sources the EL10 patch declares by URL.
    for file_name, entry in archives.items():
        if file_name not in fetched and (f"#/{file_name}" in spec or entry["url"] in spec):
            fetched[file_name] = fetch(cache, file_name, entry["url"], entry["sha256"])

    if crates:
        lines, listing = [], []
        number = CRATE_SOURCE_BASE + 2
        for (crate, version), info in sorted(crates.items()):
            if info[0] == "registry":
                file_name = f"{crate}-{version}.crate"
                url = f"https://static.crates.io/crates/{crate}/{file_name}"
                fetched[file_name] = fetch(cache, file_name, url, info[1])
                listing.append(f"registry {crate} {version} {info[1]}")
            else:
                _, repo, rev = info
                file_name = f"{crate}-{rev}.tar.gz"
                url = (
                    f"{repo.replace('github.com', 'codeload.github.com')}/tar.gz/{rev}#/{file_name}"
                )
                fetched[file_name] = fetch(cache, file_name, url.split("#")[0], None)
                listing.append(
                    f"git {crate} {version} {digest(fetched[file_name], 'sha256')} {repo} {rev}"
                )
            lines.append(f"Source{number}:     {url}")
            number += 1
        shutil.copy2(PACKAGING / "cargo-vendor.sh", target / "cargo-vendor.sh")
        (target / "crates.list").write_text("\n".join(listing) + "\n")
        header = [
            "# Crates of the Cargo.lock files in packaging/aurora/upstream.yaml.",
            "BuildRequires:  cargo",
            f"Source{CRATE_SOURCE_BASE}:     cargo-vendor.sh",
            f"Source{CRATE_SOURCE_BASE + 1}:     crates.list",
            *lines,
            "",
        ]
        spec = spec.replace("\n%description", "\n" + "\n".join(header) + "\n%description", 1)
        export = 'export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true'
        script, listing_source = CRATE_SOURCE_BASE, CRATE_SOURCE_BASE + 1
        unpack = (
            f'bash %{{SOURCE{script}}} %{{SOURCE{listing_source}}} "%{{_sourcedir}}" "$CARGO_HOME"'
        )
        spec, count = re.subn(
            r"^%build\n", lambda m: f"%build\n{export}\n{unpack}\n", spec, flags=re.M
        )
        if count != 1:
            sys.exit(f"{name}: expected one %build section")
        spec = re.sub(r"^%check\n", lambda m: f"%check\n{export}\n", spec, flags=re.M)

    spec_path.write_text(spec)
    if fetched:
        (target / "sources").write_text(
            "".join(
                sorted(
                    f"SHA512 ({file_name}) = {digest(path, 'sha512')}\n"
                    for file_name, path in fetched.items()
                )
            )
        )
    print(f"imported {name}: {len(fetched)} fetched source(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "tunaos-aurora")
    args = parser.parse_args()
    manifest = yaml.safe_load((PACKAGING / "upstream.yaml").read_text())
    args.cache.mkdir(parents=True, exist_ok=True)
    checkout = args.cache / f"fedora-aurora-{manifest['commit']}"
    if not checkout.is_dir():
        partial = checkout.with_name(checkout.name + ".part")
        shutil.rmtree(partial, ignore_errors=True)
        subprocess.run(["git", "init", "--quiet", str(partial)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(partial),
                "fetch",
                "--quiet",
                "--depth=1",
                manifest["repository"],
                manifest["commit"],
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(partial), "checkout", "--quiet", "FETCH_HEAD"], check=True)
        partial.rename(checkout)
    for name in args.packages or manifest["packages"]:
        import_package(name, manifest["packages"][name], checkout, args.cache)


if __name__ == "__main__":
    main()
