#!/usr/bin/env python3
"""Keep one current build per package: the utah-packages repository shape.

projectbluefin/utah-packages publishes only what is current: each publication
seeds from the previous image and REPLACES what it rebuilt. The hummingbird
R2 prefix instead accumulated every build since 2026-08 (14,321 RPMs, 32 GB on
2026-11-14), and 8,794 (name, arch) pairs: the newest build of each, without
debuginfo and debugsource, is 6,284 RPMs and 6.8 GB. dnf installs only the
newest anyway, so the older builds are bytes no consumer resolves.

  select  read an rpm-md primary.xml(.gz) and print, one per line, the
          location href of the newest build of every (name, arch), leaving out
          -debuginfo, -debugsource and source packages. The ORAS bootstrap
          downloads exactly that list.

  prune   before a wave is placed into a seeded tree: drop -debuginfo and
          -debugsource from the staged wave, and drop from the tree every
          package that a staged build of the same (name, arch) supersedes.
          The wave then adds the new builds, as utah's "replace what built".
          A KEEP_PREVIOUS name also keeps the one build before the current.

Version order is rpm's (rpmvercmp: ~ sorts first, ^ after the end of a
version), so that a package is never kept over a newer build.
"""
from __future__ import annotations

import argparse
import gzip
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

COMMON = '{http://linux.duke.edu/metadata/common}'
DEBUG_SUFFIXES = ('-debuginfo', '-debugsource')
# Consumers pin these to an exact version-release (tunaOS tunaos.toml), so the
# build a release replaces stays until the next one: tunaOS#5926.
KEEP_PREVIOUS = frozenset({'tuna-desktop'})


def _alpha(c):
    return ('a' <= c <= 'z') or ('A' <= c <= 'Z')


def _digit(c):
    return '0' <= c <= '9'


def rpmvercmp(a: str, b: str) -> int:
    """rpm's rpmvercmp(): -1, 0 or 1."""
    if a == b:
        return 0
    i = j = 0
    while i < len(a) or j < len(b):
        while i < len(a) and not (_alpha(a[i]) or _digit(a[i])) and a[i] not in '~^':
            i += 1
        while j < len(b) and not (_alpha(b[j]) or _digit(b[j])) and b[j] not in '~^':
            j += 1
        a_tilde = i < len(a) and a[i] == '~'
        b_tilde = j < len(b) and b[j] == '~'
        if a_tilde or b_tilde:
            if not a_tilde:
                return 1
            if not b_tilde:
                return -1
            i += 1
            j += 1
            continue
        a_caret = i < len(a) and a[i] == '^'
        b_caret = j < len(b) and b[j] == '^'
        if a_caret or b_caret:
            if i >= len(a):
                return -1
            if j >= len(b):
                return 1
            if not a_caret:
                return 1
            if not b_caret:
                return -1
            i += 1
            j += 1
            continue
        if i >= len(a) or j >= len(b):
            break
        numeric = _digit(a[i])
        kind = _digit if numeric else _alpha
        si = i
        while i < len(a) and kind(a[i]):
            i += 1
        sj = j
        while j < len(b) and kind(b[j]):
            j += 1
        one, two = a[si:i], b[sj:j]
        if not two:
            return 1 if numeric else -1
        if numeric:
            one, two = one.lstrip('0'), two.lstrip('0')
            if len(one) != len(two):
                return 1 if len(one) > len(two) else -1
        if one != two:
            return 1 if one > two else -1
    if i >= len(a) and j >= len(b):
        return 0
    return -1 if i >= len(a) else 1


def evrcmp(left, right) -> int:
    for x, y in zip(left, right):
        result = rpmvercmp(str(x or '0'), str(y or '0'))
        if result:
            return result
    return 0


def is_debug(name: str) -> bool:
    return name.endswith(DEBUG_SUFFIXES)


def open_metadata(path: pathlib.Path):
    """Open primary.xml, .gz or .zst. createrepo_c >= 1.0 writes zstd by
    default (bootstrap run 47019239151 got primary.xml.zst on the runner)."""
    if path.suffix == '.gz':
        return gzip.open(path, 'rb')
    if path.suffix == '.zst':
        try:
            from compression import zstd  # Python >= 3.14
            return zstd.open(path, 'rb')
        except ImportError:
            import io
            data = subprocess.run(['zstd', '-dc', str(path)], check=True,
                                  capture_output=True).stdout
            return io.BytesIO(data)
    return open(path, 'rb')


def read_primary(path: pathlib.Path):
    """(name, arch, (epoch, version, release), href, build time) per package."""
    with open_metadata(path) as stream:
        for _, element in ET.iterparse(stream):
            if element.tag != COMMON + 'package':
                continue
            version = element.find(COMMON + 'version')
            built = element.find(COMMON + 'time')
            yield (element.findtext(COMMON + 'name'), element.findtext(COMMON + 'arch'),
                   (version.get('epoch') or '0', version.get('ver'), version.get('rel')),
                   element.find(COMMON + 'location').get('href'),
                   int(built.get('build') or 0) if built is not None else 0)
            element.clear()


def later(left, right) -> bool:
    """Whether build (evr, built) is the current one over (evr, built).

    The newest BUILD wins, and version order only breaks a tie. The prefix
    held 1.fc43 builds from the old Rawhide root beside their 1.bfin1
    rebuilds in the right root; rpm orders fc43 above bfin1, so a version
    rule kept the wrong-root build (ffmpeg-free-8.1.2-12.1.fc43 needs
    GLIBC_2.44, which Hummingbird's glibc 2.43 lacks).
    """
    (left_evr, left_built), (right_evr, right_built) = left, right
    if left_built != right_built:
        return left_built > right_built
    return evrcmp(left_evr, right_evr) > 0


def newest(packages):
    best = {}
    for name, arch, evr, href, built in packages:
        if arch == 'src' or is_debug(name):
            continue
        key = (name, arch)
        if key not in best or later((evr, built), best[key][:2]):
            best[key] = (evr, built, href)
    return best


def previous(packages, current):
    """The hrefs of the build before the current one, per KEEP_PREVIOUS (name, arch).

    `current` maps (name, arch) to the EVR that is current after this publish.
    Only a lower EVR counts: dnf would install a higher one, so keeping it
    would undo a rollback. Debug and source entries have no current EVR.
    """
    older = (p for p in packages
             if p[0] in KEEP_PREVIOUS and (p[0], p[1]) in current
             and evrcmp(p[2], current[(p[0], p[1])]) < 0)
    return {entry[2] for entry in newest(older).values()}


def select(primary: pathlib.Path) -> list[str]:
    return sorted(entry[2] for entry in newest(read_primary(primary)).values())


def repo_primary(repo: pathlib.Path) -> pathlib.Path:
    import re
    repomd = (repo / 'repodata' / 'repomd.xml').read_text()
    match = re.search(r'<data type="primary">.*?<location href="([^"]+)"', repomd, re.S)
    if not match:
        raise SystemExit(f'{repo}/repodata/repomd.xml names no primary')
    return repo / match.group(1)


def staged_headers(staged: pathlib.Path):
    for package in sorted(staged.rglob('*.rpm')):
        if package.name.endswith('.src.rpm'):
            continue
        out = subprocess.run(
            ['rpm', '-qp', '--nosignature', '--nodigest',
             '--qf', '%{NAME}\t%{ARCH}\t%{EPOCHNUM}\t%{VERSION}\t%{RELEASE}', str(package)],
            check=True, capture_output=True, text=True).stdout
        name, arch, epoch, version, release = out.split('\t')
        yield name, arch, (epoch, version, release), package


def prune(repo: pathlib.Path, staged: pathlib.Path) -> tuple[int, int]:
    """Drop staged debug packages; keep one current build per tree package.

    A staged build replaces every tree build of its (name, arch), whatever
    the versions say -- the wave is what the factory builds now (utah's
    "replace what built"). Among the rest of the tree, the newest build of
    each (name, arch) stays, so leftovers of an earlier publication go too.
    KEEP_PREVIOUS names also keep the newest build of an earlier version.
    """
    wave = {}
    dropped_staged = 0
    for name, arch, evr, package in staged_headers(staged):
        if is_debug(name):
            package.unlink()
            dropped_staged += 1
            continue
        wave[(name, arch)] = evr
    tree = list(read_primary(repo_primary(repo)))
    kept = {key: entry for key, entry in newest(tree).items() if key not in wave}
    keep = {entry[2] for entry in kept.values()}
    keep |= previous(tree, {**{key: entry[0] for key, entry in kept.items()}, **wave})
    dropped_tree = 0
    for _name, _arch, _evr, href, _built in tree:
        target = repo / href
        if href not in keep and target.is_file():
            target.unlink()
            dropped_tree += 1
    return dropped_staged, dropped_tree


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='operation', required=True)
    s = sub.add_parser('select')
    s.add_argument('--primary', type=pathlib.Path, required=True)
    p = sub.add_parser('prune')
    p.add_argument('--repo', type=pathlib.Path, required=True)
    p.add_argument('--staged', type=pathlib.Path, required=True)
    args = parser.parse_args()
    if args.operation == 'select':
        hrefs = select(args.primary)
        if not hrefs:
            raise SystemExit('primary lists no installable package')
        sys.stdout.write(''.join(h + '\n' for h in hrefs))
    else:
        staged_count, tree_count = prune(args.repo, args.staged)
        print(f'pruned {staged_count} staged debug package(s) and '
              f'{tree_count} superseded or debug package(s) from {args.repo}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
