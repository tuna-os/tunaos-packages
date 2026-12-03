#!/usr/bin/env python3
"""Hold back the builds that would break the served tree, publish the rest.

projectbluefin/utah-packages does this in tools/publish_holdback.py: "a
library whose soname moved keeps its previous build, with whatever this
publication built against it, until its consumers resolve against the new
one." publish-rpm-wave.sh's reverse-dependency gate refuses a whole wave when
one build breaks a served package. The first hummingbird ORAS bootstrap
(run 47037182880) was refused for libcdio (libcdio.so.19 left, so gvfs and
libcdio-paranoia broke), cosmic-session 1.9.0 (no cosmic-comp >= 1.9.0) and
gnome-shell-extension-common (no gnome-shell >= 51 in this view). The other
396 packages of the wave broke nothing.

This runs the same simulation (check-reverse-deps.py), moves every staged
RPM built from the source package of a culprit into HELD, and repeats until
the wave passes. A culprit is a wave package that cannot install, or a wave
package that replaces a served package whose capability a survivor lost.
The gate in publish-rpm-wave.sh still runs afterwards, unchanged.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from module_loader import load_script  # noqa: E402

MAX_ROUNDS = 25


def staged_sources(staged: pathlib.Path) -> dict[pathlib.Path, str]:
    result = {}
    for package in sorted(staged.rglob('*.rpm')):
        if package.name.endswith('.src.rpm') or 'repodata' in package.parts:
            continue
        result[package] = subprocess.run(
            ['rpm', '-qp', '--nosignature', '--nodigest', '--qf', '%{SOURCERPM}', str(package)],
            check=True, capture_output=True, text=True).stdout.strip()
    return result


def culprits(report: dict, served: dict, wave: dict) -> set[str]:
    """Source RPMs of the wave packages to hold back."""
    names = set(report['wave_uninstallable'])
    replaced = set(report['replaced'])
    for _, lost in report['broken_reverse_deps'].items():
        for dep in lost:
            capability = dep.split(' ')[0]
            names |= set(served['provides'].get(capability, ())) & replaced
    return {wave['packages'][n]['srpm'] for n in names
            if n in wave['packages'] and wave['packages'][n].get('srpm')}


def hold_back(repo: pathlib.Path, staged: pathlib.Path, held: pathlib.Path) -> list[str]:
    rdeps = load_script('rdeps', 'check-reverse-deps.py')
    gap = rdeps.load('gap', 'gap_engine.py')
    vercmp = rdeps.load('rpm_vercmp', 'rpm_vercmp.py')
    served = gap.parse_primary(rdeps.local_primary(repo))
    held_sources: list[str] = []
    for _ in range(MAX_ROUNDS):
        sources = staged_sources(staged)
        if not sources:
            break
        shutil.rmtree(staged / 'repodata', ignore_errors=True)
        subprocess.run(['createrepo_c', '--quiet', str(staged)], check=True)
        wave = gap.parse_primary(rdeps.local_primary(staged))
        shutil.rmtree(staged / 'repodata', ignore_errors=True)
        report = rdeps.simulate(served, wave, vercmp)
        bad = culprits(report, served, wave)
        if not bad:
            if report['broken_reverse_deps'] or report['wave_uninstallable']:
                raise SystemExit('the wave breaks the served tree and no staged build is to blame: '
                                 + json.dumps(report, default=sorted))
            break
        held.mkdir(parents=True, exist_ok=True)
        for package, source in sources.items():
            if source in bad:
                package.rename(held / package.name)
        held_sources.extend(sorted(bad))
    else:
        raise SystemExit(f'still breaking after {MAX_ROUNDS} rounds of hold-back')
    return held_sources


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--repo', type=pathlib.Path, required=True,
                        help='the served tree, with repodata/')
    parser.add_argument('--staged', type=pathlib.Path, required=True)
    parser.add_argument('--held', type=pathlib.Path, required=True)
    args = parser.parse_args()
    if not (args.repo / 'repodata' / 'repomd.xml').is_file():
        print(f'{args.repo} has no repodata; nothing served, nothing to hold back')
        return 0
    held = hold_back(args.repo, args.staged, args.held)
    if held:
        print(f'held back {len(held)} source package(s) that would break the served tree:')
        for source in held:
            print(f'  {source}')
    else:
        print('held back nothing: the wave keeps the served tree installable')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
