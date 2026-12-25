#!/usr/bin/env python3
"""Print NAME-VERSION-RELEASE for every package a published rpm-md index serves.

    list-served-nvrs.py https://repo.tunaos.org/hummingbird/20251124-x86_64/
    list-served-nvrs.py URL --except-names rebuild.txt

Output feeds `build-chain.sh --served-nvrs`: one NVR per line, deduplicated.
Epoch is deliberately dropped -- the skip compares against `rpmspec
--queryformat %{NAME}-%{VERSION}-%{RELEASE}`, which has no epoch either.

`--except-names FILE` withholds the NVRs of the SOURCE-or-BINARY names listed
in FILE, so the chain rebuilds them even though the index serves them. That is
the only way an already-served package ever gets rebuilt: "served" is the
chain's durable record of "exists", and a package built in the WRONG root
exists at exactly the NVR the right root would produce. The leak this exists
for is #629's: `libavutil-free`, `libavfilter-free` and `zvbi` were built on
the Rawhide buildroot, require `libm.so.6(GLIBC_2.44)` that Hummingbird's
glibc 2.43 cannot provide, and survived the 2026-09-02 move to the Fedora 44
root untouched -- still served, still uninstallable, on 2026-10-24.
`scripts/check-hummingbird-installability.py --print-rebuild-names` writes the
file; it names binary packages, and the skip is keyed on the SOURCE name the
chain builds, so both the binary name and its source are withheld.

`--except-requires SONAME` withholds, the same way, every source build with a
binary that requires SONAME. It is for a library the base has replaced but
still indexes: Hummingbird moved to perl 5.44 and keeps its old perl-libs in
the index, so the checker finds libperl.so.5.42 and does not name liboping
(#1514). The same serves for an ABI this chain once built itself and still
serves, such as libcrypto.so.4 (#1252). A build stops matching once its
rebuild no longer requires SONAME, although the old build stays indexed.

`--except-glibc-newer-than X.Y` withholds, the same way, every source build
with a binary that requires a symbol version GLIBC_A.B above X.Y. It is for
builds that linked against the glibc this chain once built itself: that glibc
is served too and satisfies them, so the checker does not name them (#1252).
GLIBC_PRIVATE, GLIBC_ABI_* and provides do not count.

An unreachable or empty index prints nothing and exits 0: a first publish
legitimately has nothing served, and the caller must build, not crash. An
index that was fetched but cannot be decoded is an error: treating it as empty
rebuilds everything.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from rpm_primary_index import read_primary  # noqa: E402


def fetch(url: str) -> bytes:
    # curl, not urllib: the CI egress proxy 403s urllib's requests.
    run = subprocess.run(["curl", "-sfL", "--max-time", "120", url],
                         capture_output=True)
    if run.returncode != 0:
        return b""
    return run.stdout


def requires_any(body: str, sonames: set[str]) -> bool:
    """Whether a <package> body requires one of `sonames`, at any symbol
    version. Its provides do not count."""
    block = re.search(r"<rpm:requires>(.*?)</rpm:requires>", body, re.S)
    return bool(block) and any(
        name.split("(", 1)[0] in sonames
        for name in re.findall(r'\bname="([^"]+)"', block.group(1)))


def glibc_version(text: str) -> tuple[int, ...]:
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)+", text):
        raise argparse.ArgumentTypeError(f"not a glibc version: {text!r}")
    return tuple(int(part) for part in text.split("."))


def requires_newer_glibc(body: str, limit: tuple[int, ...]) -> bool:
    """Whether a <package> body requires a GLIBC_X.Y symbol version above
    `limit`. Its provides do not count."""
    block = re.search(r"<rpm:requires>(.*?)</rpm:requires>", body, re.S)
    return bool(block) and any(
        glibc_version(version) > limit
        for version in re.findall(r"\(GLIBC_([0-9]+(?:\.[0-9]+)+)\)", block.group(1)))


def nvrs(data: str, withheld: set[str],
         retired: set[str] = frozenset(),
         glibc_limit: tuple[int, ...] | None = None) -> list[str]:
    """Served NVRs in document order, minus everything `withheld` reaches.

    A withheld BINARY name withholds every binary of the SAME SOURCE BUILD,
    not just itself. The chain builds sources and keys its skip on the first
    binary `rpmspec -q` names for the spec: withholding `libavutil-free`
    alone leaves `ffmpeg-free` in the list, ffmpeg is skipped as served, and
    libavutil-free is never rebuilt -- the leak survives exactly as it has
    since September.

    A binary that requires a soname in `retired`, or a glibc symbol version
    above `glibc_limit`, withholds its own source build only: the index keeps
    superseded builds, and by name an old one would withhold the rebuild that
    replaced it.
    """
    parsed = []
    leaked = set()
    withheld = set(withheld)
    for block in re.finditer(r'<package type="rpm">(.*?)</package>', data, re.S):
        body = block.group(1)
        name = re.search(r"<name>([^<]+)</name>", body)
        evr = re.search(r'ver="([^"]+)" rel="([^"]+)"', body)
        if not name or not evr:
            continue
        source = re.search(r"<rpm:sourcerpm>([^<]*)</rpm:sourcerpm>", body)
        source_nvr = ""
        if source and source.group(1).endswith(".src.rpm"):
            source_nvr = source.group(1)[: -len(".src.rpm")]
        nvr = f"{name.group(1)}-{evr.group(1)}-{evr.group(2)}"
        if ((retired and requires_any(body, retired))
                or (glibc_limit and requires_newer_glibc(body, glibc_limit))):
            leaked.add(source_nvr or nvr)
        parsed.append((name.group(1), nvr, source_nvr))
    sources = leaked | {
        source_nvr for name, _, source_nvr in parsed
        if source_nvr and name in withheld
    }
    out, seen = [], set()
    for name, nvr, source_nvr in parsed:
        # `nvr in leaked`: a leaked binary whose entry names no source rpm.
        if (name in withheld or (source_nvr and source_nvr in sources)
                or nvr in leaked or nvr in seen):
            continue
        seen.add(nvr)
        out.append(nvr)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("baseurl")
    ap.add_argument("--except-names", type=pathlib.Path,
                    help="file of package names to withhold from the skip "
                         "list, so the chain rebuilds them (see the module "
                         "docstring: an ABI leak outlives every wave "
                         "otherwise)")
    ap.add_argument("--except-requires", action="append", default=[],
                    metavar="SONAME",
                    help="also withhold every source build with a binary that "
                         "requires this soname. Repeatable.")
    ap.add_argument("--except-glibc-newer-than", type=glibc_version,
                    metavar="X.Y",
                    help="also withhold every source build with a binary that "
                         "requires a GLIBC_ symbol version above this one.")
    args = ap.parse_args(argv)

    withheld: set[str] = set()
    if args.except_names:
        # No `if exists`: silently ignoring a missing exception list means
        # silently skipping the rebuild it exists to force.
        withheld = {line.strip() for line in
                    args.except_names.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.startswith("#")}

    base = args.baseurl.rstrip("/")
    repomd = fetch(f"{base}/repodata/repomd.xml").decode(errors="replace")
    m = re.search(r'href="(repodata/[^"]*primary\.xml[^"]*)"', repomd)
    if not m:
        return
    raw = fetch(f"{base}/{m.group(1)}")
    if not raw:
        return
    for nvr in nvrs(read_primary(m.group(1), raw).decode(errors="replace"), withheld,
                    set(args.except_requires),
                    args.except_glibc_newer_than):
        print(nvr)


if __name__ == "__main__":
    main()
