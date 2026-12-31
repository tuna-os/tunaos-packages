#!/usr/bin/env python3
"""Stage an unmodified, verified copy of negativo17's nvidia-driver-selinux.

tunaOS needs this one package when negativo17.org is down (tunaOS#6060), for
EL10, Fedora 44 and Fedora 45 (--dist el10|fc44|fc45). The owner approved this package
only, so its name is a constant and not an option.

The output folder holds the binary RPM, its source RPM (the package is
GPL-3.0-only) and provenance.json. Nothing in it depends on the time or the
machine, so the same upstream files always give the same image digest.

Any doubt is an error, and the caller then leaves the published copy as it is:
  * the site does not answer, or x86_64 and aarch64 offer different files;
  * a checksum differs from the repository index;
  * an RPM is not signed by the key committed in packaging/keys;
  * the name, architecture, dist tag or licence is not the approved one;
  * the site offers an older version than the published copy, or other bytes
    under the same version.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from rpm_primary_index import read_primary  # noqa: E402
from rpm_vercmp import compare_evr  # noqa: E402

PACKAGE = "nvidia-driver-selinux"
LICENSE = "GPL-3.0-only"
REPOS = {
    "el10": "https://negativo17.org/repos/nvidia/epel-10",
    "fc44": "https://negativo17.org/repos/nvidia/fedora-44",
    "fc45": "https://negativo17.org/repos/nvidia/fedora-45",
}
DIST = "el10"
BASE = REPOS[DIST]
ARCHES = ("x86_64", "aarch64")
KEY = ROOT / "packaging/keys/RPM-GPG-KEY-negativo17"
FINGERPRINT = "0C5D0F470484AE2FC40A9B6597F3008993E8909B"
MAX_BYTES = 20_000_000
COMMON = "{http://linux.duke.edu/metadata/common}"
RPM = "{http://linux.duke.edu/metadata/rpm}"
REPO = "{http://linux.duke.edu/metadata/repo}"


class CopyError(RuntimeError):
    """The upstream package cannot be copied; keep the published copy."""


def fetch(url: str, attempts: int = 5, delay: float = 10) -> bytes:
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise CopyError(f"{url} is larger than {MAX_BYTES} bytes")
            return data
        except OSError as error:  # URLError, HTTPError, timeouts and resets
            if attempt == attempts:
                raise CopyError(f"{url}: {error} ({attempts} attempts)") from error
            time.sleep(delay)
    raise AssertionError("unreachable")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def newest(primary: bytes) -> dict[str, str]:
    """The newest PACKAGE in an rpm-md primary index."""
    found: dict[str, str] | None = None
    for package in ET.fromstring(primary).iter(f"{COMMON}package"):
        if package.findtext(f"{COMMON}name") != PACKAGE:
            continue
        version = package.find(f"{COMMON}version").attrib
        checksum = package.find(f"{COMMON}checksum")
        if checksum.get("type") != "sha256":
            raise CopyError(f"{PACKAGE}: the index has no sha256 checksum")
        row = {
            "evr": f"{version['epoch']}:{version['ver']}-{version['rel']}",
            "href": package.find(f"{COMMON}location").get("href"),
            "sha256": checksum.text,
            "srpm": package.findtext(f"{COMMON}format/{RPM}sourcerpm"),
        }
        if found is None or compare_evr(row["evr"], found["evr"]) > 0:
            found = row
    if found is None:
        raise CopyError(f"the index does not list {PACKAGE}")
    for name in (found["href"], found["srpm"]):
        if not re.fullmatch(r"[A-Za-z0-9._+~^-]+\.rpm", name or ""):
            raise CopyError(f"unexpected file name in the index: {name!r}")
    return found


def index(arch: str) -> dict[str, str]:
    base = f"{BASE}/{arch}"
    repomd = ET.fromstring(fetch(f"{base}/repodata/repomd.xml"))
    data = repomd.find(f"{REPO}data[@type='primary']")
    if data is None:
        raise CopyError(f"{base}: repomd.xml lists no primary index")
    href = data.find(f"{REPO}location").get("href")
    raw = fetch(f"{base}/{href}")
    if sha256(raw) != data.findtext(f"{REPO}checksum"):
        raise CopyError(f"{base}/{href}: checksum differs from repomd.xml")
    return newest(read_primary(href, raw))


def key_fingerprints() -> list[str]:
    """Primary key fingerprints in the committed key file."""
    listing = subprocess.run(
        ["gpg", "--batch", "--with-colons", "--show-keys", str(KEY)],
        check=True, capture_output=True, text=True).stdout.splitlines()
    return [listing[i + 1].split(":")[9]
            for i, line in enumerate(listing) if line.startswith("pub:")]


def verify(path: pathlib.Path, source: bool) -> dict[str, str]:
    """Check signature and identity against the committed key only."""
    if key_fingerprints() != [FINGERPRINT]:
        raise CopyError(f"{KEY.name} is not the one key {FINGERPRINT}")
    with tempfile.TemporaryDirectory() as db:
        rpm = ["rpm", "--dbpath", db]
        subprocess.run([*rpm, "--initdb"], check=True)
        subprocess.run([*rpm, "--import", str(KEY)], check=True)
        check = subprocess.run([*rpm, "--checksig", str(path)],
                               capture_output=True, text=True)
        # A zero exit alone also covers an unsigned package with good digests.
        if check.returncode != 0 or not check.stdout.rstrip().endswith("signatures OK"):
            raise CopyError(f"{path.name}: not signed by the committed key: "
                            f"{check.stdout.strip()}")
        fields = ("NAME", "EPOCHNUM", "VERSION", "RELEASE", "ARCH", "LICENSE")
        values = subprocess.run(
            [*rpm, "-qp", "--qf", "|".join(f"%{{{f}}}" for f in fields), str(path)],
            check=True, capture_output=True, text=True).stdout.split("|")
    tags = dict(zip(fields, values, strict=True))
    if tags["NAME"] != PACKAGE:
        raise CopyError(f"{path.name}: the package is {tags['NAME']}")
    if not source and tags["ARCH"] != "noarch":
        raise CopyError(f"{path.name}: architecture {tags['ARCH']}, expected noarch")
    if tags["LICENSE"] != LICENSE:
        raise CopyError(f"{path.name}: licence is now {tags['LICENSE']!r}; a person must "
                        "check that it permits a copy")
    if not tags["RELEASE"].endswith(f".{DIST}"):
        raise CopyError(f"{path.name}: release {tags['RELEASE']} is not {DIST}")
    return tags


def check_against_published(new: dict, published: dict) -> None:
    order = compare_evr(new["evr"], published["evr"])
    if order < 0:
        raise CopyError(f"the site offers {new['evr']}, older than the copy {published['evr']}")
    if order == 0 and new["files"] != published["files"]:
        raise CopyError(f"the files of {new['evr']} changed without a new version")


def stage(output: pathlib.Path, published: dict | None = None) -> dict:
    rows = {arch: index(arch) for arch in ARCHES}
    row = rows[ARCHES[0]]
    if any(other != row for other in rows.values()):
        raise CopyError(f"the architectures offer different packages: {rows}")
    output.mkdir(parents=True)
    files = {}
    for name, folder, source in ((row["href"], ARCHES[0], False), (row["srpm"], "SRPMS", True)):
        url = f"{BASE}/{folder}/{name}"
        data = fetch(url)
        if not source and sha256(data) != row["sha256"]:
            raise CopyError(f"{url}: checksum differs from the repository index")
        path = output / name
        path.write_bytes(data)
        tags = verify(path, source)
        evr = f"{tags['EPOCHNUM']}:{tags['VERSION']}-{tags['RELEASE']}"
        if evr != row["evr"]:
            raise CopyError(f"{name}: version {evr}, the index says {row['evr']}")
        files[name] = {"url": url, "sha256": sha256(data)}
    provenance = {
        "package": PACKAGE,
        "evr": row["evr"],
        "license": LICENSE,
        "signed_by": FINGERPRINT,
        "files": files,
    }
    if published is not None:
        check_against_published(provenance, published)
    (output / "provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return provenance


def select(dist: str) -> None:
    global DIST, BASE
    DIST, BASE = dist, REPOS[dist]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", choices=sorted(REPOS), default="el10")
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--published", type=pathlib.Path,
                        help="provenance.json of the copy that is live now")
    args = parser.parse_args()
    select(args.dist)
    published = json.loads(args.published.read_text()) if args.published else None
    try:
        provenance = stage(args.output, published)
    except CopyError as error:
        print(f"::error title={PACKAGE} was not copied::{error}", file=sys.stderr)
        return 1
    print(json.dumps(provenance, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
