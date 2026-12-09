"""Tests for wolfi/scripts/order.py and the apk format of scripts/oras_distribution.py."""
import json
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
ROOT = REPO / 'wolfi'
sys.path.insert(0, str(REPO / 'scripts'))
import oras_distribution as d  # noqa: E402


def order(*args):
    out = subprocess.run([sys.executable, str(ROOT / 'scripts/order.py'), *args],
                         check=True, capture_output=True, text=True).stdout
    return out.split()


def test_every_recipe_once_and_dependencies_first():
    names = order()
    assert sorted(names) == sorted(p.stem for p in (ROOT / 'recipes').glob('*.yaml'))
    # bootc builds against ostree-dev, which recipes/ostree.yaml makes.
    assert names.index('ostree') < names.index('bootc')


def test_changed_pulls_in_dependents():
    # Other recipes (flatpak, the desktops) need ostree too, so check only what bootc needs.
    names = order('--changed', 'recipes/ostree.yaml')
    assert names.index('ostree') < names.index('bootc')
    names = order('--changed', 'recipes/dracut.yaml')
    assert 'dracut' in names and 'bootc' not in names
    # bootc alone still builds ostree, which it builds against.
    assert order('--changed', 'recipes/bootc.yaml') == ['ostree', 'bootc']


def test_recipe_name_matches_file():
    import yaml
    for p in (ROOT / 'recipes').glob('*.yaml'):
        assert yaml.safe_load(p.read_text())['package']['name'] == p.stem


def test_kde_sources_come_from_the_cdn():
    # download.kde.org redirects to a random mirror; mirrors.mit.edu timed out for qca and
    # pulseaudio-qt (tunaos-packages#1211, run 48183228465). cdn.download.kde.org serves the
    # same files (same sha256) itself.
    bad = [p.name for p in (ROOT / 'recipes').glob('*.yaml') if '//download.kde.org/' in p.read_text()]
    assert not bad, f'use https://cdn.download.kde.org/ in: {bad}'


def test_configure_opts_have_no_unquoted_semicolon():
    # The opts go to a shell: an unquoted -DLIST=a;b;c ends the command at the first ';'
    # (qca ran "softstore", exit 127, tunaos-packages#1211, run 48180735590).
    import re

    import yaml
    bad = []
    for p in (ROOT / 'recipes').glob('*.yaml'):
        for step in yaml.safe_load(p.read_text()).get('pipeline') or []:
            opts = str((step.get('with') or {}).get('opts') or '')
            if re.search(r'''=[^\s"']*;''', opts):
                bad.append(p.name)
    assert not bad, f'quote the semicolon list in: {bad}'


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / 'repo'
    (r / 'x86_64').mkdir(parents=True)
    (r / 'x86_64' / 'APKINDEX.tar.gz').write_bytes(b'index')
    (r / 'x86_64' / 'bootc-1.0-r0.apk').write_bytes(b'apk')
    (r / 'tunaos-wolfi.rsa.pub').write_bytes(b'key')
    return r


def test_apk_repository_roundtrip(repo, tmp_path):
    selected = d.scope('apk', 'wolfi', 'x86_64')
    identity = d.prepare(repo, tmp_path / 'layout', selected)
    assert d.prepare(repo, tmp_path / 'again', selected) == identity
    d.extract(tmp_path / 'layout', identity, tmp_path / 'out', selected)
    for p in repo.rglob('*'):
        if p.is_file():
            assert (tmp_path / 'out' / p.relative_to(repo)).read_bytes() == p.read_bytes()
    index = json.loads((tmp_path / 'layout' / 'index.json').read_text())
    assert d.read_blob(tmp_path / 'layout', index['manifests'][0], d.MANIFEST)


def test_seeded_changed_leaves_out_what_it_builds_on():
    # With a seed repository, bootc alone builds; ostree comes from the seed.
    assert order('--seeded', '--changed', 'recipes/bootc.yaml') == ['bootc']
    # Dependents still rebuild: a changed ostree rebuilds bootc.
    names = order('--seeded', '--changed', 'recipes/ostree.yaml')
    assert names.index('ostree') < names.index('bootc')
