"""One breaking build must not hold a whole wave back (utah's publish holdback).

The first hummingbird ORAS bootstrap (run 47037182880) was refused because
libcdio's new build dropped libcdio.so.19 (gvfs and libcdio-paranoia broke),
cosmic-session 1.9.0 needed a cosmic-comp >= 1.9.0 nobody served, and
gnome-shell-extension-common needed gnome-shell >= 51. The other 396
packages of that wave broke nothing. hold-back-breaking-builds.py names the
source packages to keep at their previous build, and both ORAS publishers
run it before they prune or place anything.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('holdback', ROOT / 'scripts/hold-back-breaking-builds.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def test_culprits_are_the_breakers_and_the_uninstallable_by_source():
    served = {'provides': {
        'libcdio.so.19()(64bit)': {'libcdio'},
        'gvfs': {'gvfs'},
    }}
    wave = {'packages': {
        'libcdio': {'srpm': 'libcdio-2.2.0-1.bfin1.src.rpm'},
        'cosmic-session': {'srpm': 'cosmic-session-1.9.0-1.bfin1.src.rpm'},
        'papirus-icon-theme': {'srpm': 'papirus-icon-theme-20250501-1.bfin1.src.rpm'},
    }}
    report = {
        'replaced': ['libcdio', 'papirus-icon-theme'],
        'broken_reverse_deps': {'gvfs': ['libcdio.so.19()(64bit)'],
                                'libcdio-paranoia': ['libcdio.so.19()(64bit)']},
        'wave_uninstallable': {'cosmic-session': ['cosmic-comp >= 0:1.9.0']},
    }
    assert h.culprits(report, served, wave) == {
        'libcdio-2.2.0-1.bfin1.src.rpm', 'cosmic-session-1.9.0-1.bfin1.src.rpm'}


def test_a_clean_wave_has_no_culprits():
    report = {'replaced': ['a'], 'broken_reverse_deps': {}, 'wave_uninstallable': {}}
    assert h.culprits(report, {'provides': {}}, {'packages': {'a': {'srpm': 'a.src.rpm'}}}) == set()


def test_a_lost_capability_of_a_package_the_wave_did_not_replace_blames_nobody():
    served = {'provides': {'libx.so.1()(64bit)': {'libx'}}}
    report = {'replaced': [], 'broken_reverse_deps': {'y': ['libx.so.1()(64bit)']},
              'wave_uninstallable': {}}
    assert h.culprits(report, served, {'packages': {}}) == set()


def test_both_oras_publishers_hold_back_before_they_prune():
    for script in ('publish-oras-rpm.sh', 'bootstrap-oras-rpm-seed.sh'):
        text = (ROOT / 'scripts' / script).read_text()
        assert text.index('hold-back-breaking-builds.py') < text.index(
            'select-current-rpms.py prune') < text.index('bash scripts/publish-rpm-wave.sh'), script
