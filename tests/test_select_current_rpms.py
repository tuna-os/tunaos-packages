"""One current build per (name, arch): the utah-packages repository shape.

The hummingbird R2 prefix held every build since 2026-08: 14,321 RPMs and
32 GB on 2026-11-14. The newest build of each (name, arch) without debuginfo
is 6,284 RPMs and 6.8 GB, which fits one GHCR layer. The ORAS bootstrap
downloads that set, and the incremental lane replaces what a wave rebuilt,
as utah-packages does.
"""
import gzip
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('select_current', ROOT / 'scripts/select-current-rpms.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


@pytest.mark.parametrize('a,b,expected', [
    ('1.0', '1.0', 0), ('1.0', '2.0', -1), ('2.0', '1.0', 1),
    ('2.0.1', '2.0', 1), ('5.5p1', '5.5p2', -1), ('5.5p10', '5.5p1', 1),
    ('10xyz', '10.1xyz', -1), ('xyz10', 'xyz10.1', -1), ('1.0', '1.0a', -1),
    ('1.0~rc1', '1.0', -1), ('1.0~rc1', '1.0~rc2', -1), ('1.0^', '1.0', 1),
    ('1.0^git1', '1.0.1', -1), ('1.0^git1', '1.0^git2', -1), ('001', '1', 0),
    ('12.1.fc43', '12.1.bfin1', 1), ('6.1.bfin1', '6.1.fc43', -1),
    ('20260817.0', '20250814.1', 1),
])
def test_rpmvercmp_matches_rpm(a, b, expected):
    assert s.rpmvercmp(a, b) == expected
    assert s.rpmvercmp(b, a) == -expected


def write_primary(path, packages, times=None):
    times = times or {}
    body = ''.join(
        f'<package type="rpm"><name>{n}</name><arch>{a}</arch>'
        f'<version epoch="{e}" ver="{v}" rel="{r}"/>'
        f'<time file="1" build="{times.get(h, 0)}"/><location href="{h}"/></package>'
        for n, a, (e, v, r), h in packages)
    xml = ('<?xml version="1.0"?><metadata xmlns="http://linux.duke.edu/metadata/common" '
           f'xmlns:rpm="http://linux.duke.edu/metadata/rpm" packages="{len(packages)}">{body}</metadata>')
    with gzip.open(path, 'wt') as out:
        out.write(xml)


PACKAGES = [
    ('ffmpeg-free', 'x86_64', ('0', '8.1.2', '4.1.fc43'), 'ffmpeg-free-8.1.2-4.1.fc43.x86_64.rpm'),
    ('ffmpeg-free', 'x86_64', ('0', '8.1.2', '12.1.fc43'), 'build-chain/ffmpeg-free-8.1.2-12.1.fc43.x86_64.rpm'),
    ('ffmpeg-free-debuginfo', 'x86_64', ('0', '8.1.2', '12.1.fc43'), 'build-chain/ffmpeg-free-debuginfo-8.1.2-12.1.fc43.x86_64.rpm'),
    ('waybar-debugsource', 'x86_64', ('0', '0.15.0', '6.1.fc43'), 'waybar-debugsource-0.15.0-6.1.fc43.x86_64.rpm'),
    ('papirus-icon-theme', 'noarch', ('0', '20250501', '1.bfin1'), 'build-chain/papirus-icon-theme-20250501-1.bfin1.noarch.rpm'),
    ('kf6-filesystem', 'x86_64', ('1', '6.0', '1.fc43'), 'kf6-filesystem-6.0-1.fc43.x86_64.rpm'),
    ('kf6-filesystem', 'x86_64', ('0', '6.29', '1.fc43'), 'build-chain/kf6-filesystem-6.29-1.fc43.x86_64.rpm'),
]


def test_select_keeps_the_newest_build_of_each_and_no_debug(tmp_path):
    primary = tmp_path / 'primary.xml.gz'
    write_primary(primary, PACKAGES)
    assert s.select(primary) == [
        'build-chain/ffmpeg-free-8.1.2-12.1.fc43.x86_64.rpm',
        'build-chain/papirus-icon-theme-20250501-1.bfin1.noarch.rpm',
        # epoch 1 outranks a higher version at epoch 0, as in rpm
        'kf6-filesystem-6.0-1.fc43.x86_64.rpm',
    ]


def test_prune_replaces_what_the_wave_rebuilt(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    (repo / 'repodata').mkdir(parents=True)
    write_primary(repo / 'repodata' / 'abc-primary.xml.gz', PACKAGES)
    (repo / 'repodata' / 'repomd.xml').write_text(
        '<repomd><data type="primary"><location href="repodata/abc-primary.xml.gz"/></data></repomd>')
    for *_, href in PACKAGES:
        (repo / href).parent.mkdir(parents=True, exist_ok=True)
        (repo / href).write_bytes(b'x')
    staged = tmp_path / 'staged'
    staged.mkdir()
    headers = {
        'ffmpeg-free-8.1.2-13.1.bfin1.x86_64.rpm': 'ffmpeg-free\tx86_64\t0\t8.1.2\t13.1.bfin1',
        'ffmpeg-free-debuginfo-8.1.2-13.1.bfin1.x86_64.rpm': 'ffmpeg-free-debuginfo\tx86_64\t0\t8.1.2\t13.1.bfin1',
        'gpsd-3.27-1.bfin1.x86_64.rpm': 'gpsd\tx86_64\t0\t3.27\t1.bfin1',
    }
    for name in headers:
        (staged / name).write_bytes(b'x')
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    fake = bindir / 'rpm'
    fake.write_text('#!/usr/bin/env python3\nimport sys,json\n'
                    f'h={headers!r}\nimport os\nprint(h[os.path.basename(sys.argv[-1])], end="")\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{bindir}{os.pathsep}{os.environ["PATH"]}')
    dropped_staged, dropped_tree = s.prune(repo, staged)
    assert sorted(p.name for p in staged.iterdir()) == [
        'ffmpeg-free-8.1.2-13.1.bfin1.x86_64.rpm', 'gpsd-3.27-1.bfin1.x86_64.rpm']
    left = sorted(str(p.relative_to(repo)) for p in repo.rglob('*.rpm'))
    # every ffmpeg-free build and every debug package leave; of the two
    # kf6-filesystem builds only the current one stays
    assert left == ['build-chain/papirus-icon-theme-20250501-1.bfin1.noarch.rpm',
                    'kf6-filesystem-6.0-1.fc43.x86_64.rpm']
    assert (dropped_staged, dropped_tree) == (1, 5)


def test_the_newest_build_wins_over_a_higher_wrong_root_version(tmp_path):
    """1.fc43 builds from the old Rawhide root sort above their 1.bfin1
    rebuilds, so a version rule kept ffmpeg-free-8.1.2-12.1.fc43, which needs
    GLIBC_2.44 that Hummingbird lacks. The newest build is the current one."""
    primary = tmp_path / 'primary.xml.gz'
    old = 'ffmpeg-free-8.1.2-12.1.fc43.x86_64.rpm'
    new = 'build-chain/ffmpeg-free-8.1.2-12.1.bfin1.x86_64.rpm'
    write_primary(primary, [
        ('ffmpeg-free', 'x86_64', ('0', '8.1.2', '12.1.fc43'), old),
        ('ffmpeg-free', 'x86_64', ('0', '8.1.2', '12.1.bfin1'), new),
    ], times={old: 1_790_000_000, new: 1_795_000_000})
    assert s.select(primary) == [new]


def test_a_staged_build_replaces_a_higher_tree_version(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    (repo / 'repodata').mkdir(parents=True)
    tree = [('ffmpeg-free', 'x86_64', ('0', '8.1.2', '12.1.fc43'), 'ffmpeg-free-8.1.2-12.1.fc43.x86_64.rpm')]
    write_primary(repo / 'repodata' / 'abc-primary.xml.gz', tree)
    (repo / 'repodata' / 'repomd.xml').write_text(
        '<repomd><data type="primary"><location href="repodata/abc-primary.xml.gz"/></data></repomd>')
    (repo / tree[0][3]).write_bytes(b'x')
    staged = tmp_path / 'staged'
    staged.mkdir()
    (staged / 'ffmpeg-free-8.1.2-12.1.bfin1.x86_64.rpm').write_bytes(b'x')
    monkeypatch.setattr(s, 'staged_headers', lambda d: iter([
        ('ffmpeg-free', 'x86_64', ('0', '8.1.2', '12.1.bfin1'), staged / 'ffmpeg-free-8.1.2-12.1.bfin1.x86_64.rpm')]))
    assert s.prune(repo, staged) == (0, 1)
    assert not list(repo.rglob('*.rpm'))


def tuna_build(version, release='1.bfin1'):
    href = f'build-chain/tuna-desktop-{version}-{release}.x86_64.rpm'
    return ('tuna-desktop', 'x86_64', ('0', version, release), href)


BETAS = [(f'1.0.0~beta.{n}', '1.bfin1') for n in (1, 2, 3)]
BETA_4, BETA_4_REBUILT, BETA_5 = [
    (f'1.0.0~beta.{n}', f'{r}.bfin1') for n, r in ((4, 1), (4, 2), (5, 1))]


# `tree` is in build-time order, oldest first.
@pytest.mark.parametrize('tree,staged,expected', [
    # A new release keeps the one it replaces: tunaOS pins an exact NEVR.
    (BETAS, BETA_4, BETAS[2:]),
    # A rebuild of the same NEVR replaces it and keeps the release before.
    (BETAS, BETAS[2], BETAS[1:2]),
    # A wave without tuna-desktop leaves the current and previous builds.
    (BETAS, None, BETAS[1:]),
    # A staged rollback removes the newer build.
    ([BETA_4, BETA_5], BETA_4_REBUILT, [BETA_4]),
    # A rolled-back build is not "previous" in a later wave either.
    ([BETA_5, BETA_4_REBUILT], None, [BETA_4_REBUILT]),
])
def test_prune_keeps_the_previous_tuna_desktop(tmp_path, monkeypatch, tree, staged, expected):
    """tunaOS#5926: publishing beta.4 removed the beta.3 that tunaOS pins."""
    repo = tmp_path / 'repo'
    (repo / 'repodata').mkdir(parents=True)
    tree = [tuna_build(*build) for build in tree]
    write_primary(repo / 'repodata' / 'abc-primary.xml.gz', tree,
                  times={entry[3]: n for n, entry in enumerate(tree, 1)})
    (repo / 'repodata' / 'repomd.xml').write_text(
        '<repomd><data type="primary"><location href="repodata/abc-primary.xml.gz"/></data></repomd>')
    for *_, href in tree:
        (repo / href).parent.mkdir(exist_ok=True)
        (repo / href).write_bytes(b'x')
    wave = [(*tuna_build(*staged)[:3], tmp_path / 'staged.rpm')] if staged else []
    monkeypatch.setattr(s, 'staged_headers', lambda d: iter(wave))
    s.prune(repo, tmp_path)
    assert sorted(p.name for p in repo.rglob('*.rpm')) == [
        f'tuna-desktop-{v}-{r}.x86_64.rpm' for v, r in expected]
