"""The ORAS lane builds against, and skips what is in, its own seed image.

hummingbird-x86_64 publishes to GHCR (owner direction 2026-12-02) and the
R2 prefix is frozen at 2026-11-14. If the build leg kept reading R2, every
leg would rebuild what the last one published (the served-NVR skip) and
could not BuildRequire it (the buildroot's [tunaos-hummingbird]), so legs
would never accumulate toward kde, niri and xfce. On the ORAS lane the leg
materialises the seed image and every reader uses it.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.safe_load((ROOT / '.github/workflows/publish-build-chain-rpms.yml').read_text())
CFG = (ROOT / 'mock/hummingbird-ci.cfg').read_text()
R2 = 'baseurl=https://repo.tunaos.org/hummingbird/20251124-$basearch/'


def steps():
    return WORKFLOW['jobs']['build']['steps']


def step(name):
    return next(s for s in steps() if s.get('name') == name)


def test_the_oras_leg_materialises_its_seed_before_it_lists_what_is_served():
    names = [s.get('name') for s in steps()]
    seed = step("Materialise the cell's ORAS seed image")
    assert "inputs.distribution == 'oras'" in seed['if']
    assert 'materialize-consumed-repo.py' in seed['run']
    assert 'TUNAOS_REPO_DIR=' in seed['run'] and 'SERVED_INDEX=file://' in seed['run']
    assert names.index("Materialise the cell's ORAS seed image") < names.index(
        'List what the published index already serves') < names.index('Build the cell')


def test_served_nvrs_and_rebuild_names_read_the_seed_when_present():
    run = step('List what the published index already serves')['run']
    # repo.tunaos.org is gone; the default reads it through the GHCR shim.
    assert '${SERVED_INDEX:-http://127.0.0.1:8735/${R2_PATH}/}' in run
    assert '--published-index "$SERVED_INDEX"' in run


def _cfg_tail(mounted, tmp_path, monkeypatch):
    tail = CFG[CFG.index('import os as _os'):]
    config_opts = {'dnf.conf': R2 + '\n', 'plugin_conf': {'bind_mount_opts': {'dirs': []}}}
    import os
    real = os.path.isfile
    monkeypatch.setattr(os.path, 'isfile', lambda p: mounted if p.startswith('/run/tunaos-repo') else real(p))
    exec(tail, {'config_opts': config_opts})
    return config_opts


def test_the_buildroot_reads_the_mounted_seed(tmp_path, monkeypatch):
    opts = _cfg_tail(True, tmp_path, monkeypatch)
    assert 'baseurl=file:///run/tunaos-repo/repository' in opts['dnf.conf']
    assert R2 not in opts['dnf.conf']
    assert ('/run/tunaos-repo', '/run/tunaos-repo') in opts['plugin_conf']['bind_mount_opts']['dirs']


def test_without_the_mount_the_buildroot_is_unchanged(tmp_path, monkeypatch):
    opts = _cfg_tail(False, tmp_path, monkeypatch)
    assert R2 in opts['dnf.conf'] and opts['plugin_conf']['bind_mount_opts']['dirs'] == []


def test_build_chain_mounts_the_seed():
    text = (ROOT / 'scripts/build-chain.sh').read_text()
    assert 'UTAH_MOUNT_ARGS+=(-v "${TUNAOS_REPO_DIR}:/run/tunaos-repo:Z")' in text
