"""Tests for wolfi/scripts/order.py, wolfi/scripts/build.sh, and scripts/oras_distribution.py."""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest
import yaml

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


def _setup_wolfi_sandbox(tmp_path, recipes):
    """Create an isolated wolfi/ tree with scripts, recipes, and a stub docker runner."""
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    shutil.copy2(ROOT / 'scripts/order.py', scripts / 'order.py')
    shutil.copy2(ROOT / 'scripts/build.sh', scripts / 'build.sh')
    recipe_dir = tmp_path / 'recipes'
    recipe_dir.mkdir()
    for name, doc in recipes.items():
        (recipe_dir / f'{name}.yaml').write_text(yaml.safe_dump(doc, sort_keys=False))

    pkg_dir = tmp_path / 'packages' / 'x86_64'
    pkg_dir.mkdir(parents=True)

    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    calls_log = tmp_path / 'docker.calls'
    docker = bin_dir / 'docker'
    docker.write_text(
        '#!/usr/bin/env bash\n'
        'set -euo pipefail\n'
        f'printf "%s\\n" "$*" >> "{calls_log}"\n'
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    keygen) touch tunaos-wolfi.rsa tunaos-wolfi.rsa.pub ;;\n'
        '    index) touch packages/x86_64/APKINDEX.tar.gz ;;\n'
        '  esac\n'
        'done\n'
    )
    docker.chmod(0o755)
    return tmp_path, pkg_dir, bin_dir, calls_log


def test_expected_includes_main_subpackages_and_ranges(tmp_path):
    apks = set(order('--expected'))
    bootc = yaml.safe_load((ROOT / 'recipes/bootc.yaml').read_text())['package']
    assert f"bootc-{bootc['version']}-r{bootc.get('epoch', 0)}.apk" in apks
    mesa = yaml.safe_load((ROOT / 'recipes/mesa.yaml').read_text())['package']
    mesa_suffix = f"-{mesa['version']}-r{mesa.get('epoch', 0)}.apk"
    for pkg_name in ('mesa', 'mesa-dev', 'mesa-egl', 'mesa-vulkan-intel'):
        assert f'{pkg_name}{mesa_suffix}' in apks

    sandbox, pkg_dir, _, _ = _setup_wolfi_sandbox(
        tmp_path,
        {
            'foo': {
                'package': {'name': 'foo', 'version': '1.1'},
                'subpackages': [
                    {'name': '${{package.name}}-dev'},
                    {'name': 'foo-libs'},
                ],
            },
            'bar': {
                'package': {'name': 'bar', 'version': '2.0', 'epoch': 3},
                'data': [{'name': 'backends', 'items': {'gl': '1', 'vk': '2'}}],
                'subpackages': [{'range': 'backends', 'name': '${{package.name}}-${{range.key}}'}],
            },
        },
    )
    out = subprocess.run(
        [sys.executable, str(sandbox / 'scripts/order.py'), '--expected'],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert out == [
        'bar-2.0-r3.apk',
        'bar-gl-2.0-r3.apk',
        'bar-vk-2.0-r3.apk',
        'foo-1.1-r0.apk',
        'foo-dev-1.1-r0.apk',
        'foo-libs-1.1-r0.apk',
    ]

    # --missing reports a recipe even if only one of its subpackages is missing.
    for apk in ('bar-2.0-r3.apk', 'bar-gl-2.0-r3.apk', 'bar-vk-2.0-r3.apk', 'foo-1.1-r0.apk', 'foo-libs-1.1-r0.apk'):
        (pkg_dir / apk).write_bytes(b'apk')
    missing = subprocess.run(
        [sys.executable, str(sandbox / 'scripts/order.py'), '--missing', str(pkg_dir)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert missing == ['wolfi/recipes/foo.yaml']


def test_build_resign_prunes_stale_packages_and_logs_removals(tmp_path):
    sandbox, pkg_dir, bin_dir, calls_log = _setup_wolfi_sandbox(
        tmp_path,
        {
            'foo': {
                'package': {'name': 'foo', 'version': '1.1'},
                'subpackages': [{'name': '${{package.name}}-dev'}],
            },
        },
    )
    for stale in ('foo-1.2-r0.apk', 'foo-dev-1.2-r0.apk', 'deleted-1.0-r0.apk'):
        (pkg_dir / stale).write_bytes(b'stale')
    for current in ('foo-1.1-r0.apk', 'foo-dev-1.1-r0.apk'):
        (pkg_dir / current).write_bytes(b'current')

    env = {**os.environ, 'CONTAINER': 'docker', 'PATH': f"{bin_dir}:{os.environ['PATH']}"}
    res = subprocess.run(
        ['bash', str(sandbox / 'scripts/build.sh'), '--resign'],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )

    remaining = sorted(p.name for p in pkg_dir.glob('*.apk'))
    assert remaining == ['foo-1.1-r0.apk', 'foo-dev-1.1-r0.apk']
    assert (pkg_dir / 'APKINDEX.tar.gz').exists()
    for stale in ('foo-1.2-r0.apk', 'foo-dev-1.2-r0.apk', 'deleted-1.0-r0.apk'):
        assert stale in res.stdout
    for current in ('foo-1.1-r0.apk', 'foo-dev-1.1-r0.apk'):
        assert f'Pruning stale package: {current}' not in res.stdout

    sign_calls = [line for line in calls_log.read_text().splitlines() if ' sign ' in line]
    assert len(sign_calls) == 1
    assert 'foo-1.2-r0.apk' not in sign_calls[0]
    assert 'deleted-1.0-r0.apk' not in sign_calls[0]
    assert 'foo-1.1-r0.apk' in sign_calls[0]
    assert 'foo-dev-1.1-r0.apk' in sign_calls[0]


def test_build_seeded_changed_deleted_recipe_still_prunes_and_resigns(tmp_path):
    sandbox, pkg_dir, bin_dir, calls_log = _setup_wolfi_sandbox(
        tmp_path,
        {'foo': {'package': {'name': 'foo', 'version': '1.1'}}},
    )
    (pkg_dir / 'foo-1.1-r0.apk').write_bytes(b'current')
    (pkg_dir / 'deleted-1.0-r0.apk').write_bytes(b'stale')

    env = {**os.environ, 'CONTAINER': 'docker', 'SEEDED': '1', 'PATH': f"{bin_dir}:{os.environ['PATH']}"}
    res = subprocess.run(
        ['bash', str(sandbox / 'scripts/build.sh'), '--changed', 'recipes/deleted.yaml'],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert [p.name for p in pkg_dir.glob('*.apk')] == ['foo-1.1-r0.apk']
    assert 'deleted-1.0-r0.apk' in res.stdout
    assert any(' sign ' in line for line in calls_log.read_text().splitlines())


def test_build_seeded_all_stale_clears_index_without_signing_empty_glob(tmp_path):
    sandbox, pkg_dir, bin_dir, calls_log = _setup_wolfi_sandbox(tmp_path, {})
    (pkg_dir / 'deleted-1.0-r0.apk').write_bytes(b'stale')
    (pkg_dir / 'APKINDEX.tar.gz').write_bytes(b'stale-index')

    env = {**os.environ, 'CONTAINER': 'docker', 'PATH': f"{bin_dir}:{os.environ['PATH']}"}
    res = subprocess.run(
        ['bash', str(sandbox / 'scripts/build.sh'), '--resign'],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert list(pkg_dir.iterdir()) == []
    assert 'deleted-1.0-r0.apk' in res.stdout
    assert not any(' sign ' in line or ' index ' in line for line in calls_log.read_text().splitlines())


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


def test_wolfi_recipes_plan_uses_seed_sha_on_push(tmp_path):
    workflow = yaml.safe_load((REPO / '.github/workflows/wolfi-recipes.yml').read_text())
    steps = {s.get('id'): s for s in workflow['jobs']['build']['steps'] if 'id' in s}
    assert 'seed_sha=' in steps['seed']['run']
    assert steps['plan']['env']['SEED_SHA'] == '${{ steps.seed.outputs.seed_sha }}'
    plan_script = steps['plan']['run']

    repo = tmp_path / 'repo'
    (repo / 'wolfi/scripts').mkdir(parents=True)
    (repo / 'wolfi/recipes').mkdir(parents=True)
    (repo / 'wolfi/packages/x86_64').mkdir(parents=True)
    shutil.copy2(ROOT / 'scripts/order.py', repo / 'wolfi/scripts/order.py')

    def git(*args):
        return subprocess.run(
            ['git', '-C', str(repo), *args],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    git('init', '-b', 'main')
    git('config', 'user.name', 'Test')
    git('config', 'user.email', 'test@example.com')

    for name in ('appstream', 'dracut'):
        (repo / f'wolfi/recipes/{name}.yaml').write_text(
            f'package:\n  name: {name}\n  version: "1.0"\n  epoch: 0\n'
        )
        (repo / f'wolfi/packages/x86_64/{name}-1.0-r0.apk').write_bytes(b'apk')
    git('add', 'wolfi/scripts/order.py', 'wolfi/recipes')
    git('commit', '-m', 'seed commit')
    c_seed = git('rev-parse', 'HEAD')

    # Side branch commit not an ancestor of main HEAD.
    git('checkout', '--orphan', 'side')
    (repo / 'side.txt').write_text('side\n')
    git('add', 'side.txt')
    git('commit', '-m', 'side commit')
    c_side = git('rev-parse', 'HEAD')

    # Cancelled push changes appstream at the same version/epoch.
    git('checkout', 'main')
    (repo / 'wolfi/recipes/appstream.yaml').write_text(
        '# updated\npackage:\n  name: appstream\n  version: "1.0"\n  epoch: 0\n'
    )
    git('add', 'wolfi/recipes/appstream.yaml')
    git('commit', '-m', 'cancelled push')
    c_cancelled = git('rev-parse', 'HEAD')

    # Next push changes dracut only.
    (repo / 'wolfi/recipes/dracut.yaml').write_text(
        '# updated\npackage:\n  name: dracut\n  version: "1.0"\n  epoch: 0\n'
    )
    git('add', 'wolfi/recipes/dracut.yaml')
    git('commit', '-m', 'next push')
    c_next = git('rev-parse', 'HEAD')

    fake_py = tmp_path / 'fake_py'
    (fake_py / 'pip').mkdir(parents=True)
    (fake_py / 'pip/__init__.py').write_text('')
    (fake_py / 'pip/__main__.py').write_text('')

    def run_plan(event, seeded, seed_sha, pr_base='', push_base=''):
        out = tmp_path / 'github_output'
        out.write_text('')
        env = os.environ.copy()
        env['PYTHONPATH'] = f"{fake_py}:{env['PYTHONPATH']}" if env.get('PYTHONPATH') else str(fake_py)
        env.update({
            'GITHUB_OUTPUT': str(out),
            'EVENT': event,
            'SEEDED': seeded,
            'SEED_SHA': seed_sha,
            'PR_BASE': pr_base,
            'PUSH_BASE': push_base,
        })
        subprocess.run(['bash', '-c', plan_script], cwd=repo, env=env, check=True)
        for line in out.read_text().splitlines():
            if line.startswith('mode='):
                return line.split('=', 1)[1].strip()
        raise AssertionError('mode not written to GITHUB_OUTPUT')

    # Push compares against SEED_SHA, so appstream from the cancelled run is rebuilt too.
    mode = run_plan('push', '1', c_seed, push_base=c_cancelled)
    assert mode.startswith('--changed ')
    assert set(mode.split()[1:]) == {
        'wolfi/recipes/appstream.yaml',
        'wolfi/recipes/dracut.yaml',
    }

    # Push with nothing new since the seed builds nothing.
    assert run_plan('push', '1', c_next, push_base=c_cancelled) == 'none'

    # Pull requests keep PR_BASE even when SEED_SHA is set.
    assert run_plan('pull_request', '1', c_seed, pr_base=c_cancelled) == '--changed wolfi/recipes/dracut.yaml'

    # Non-ancestor SEED_SHA falls back to PUSH_BASE.
    assert run_plan('push', '1', c_side, push_base=c_cancelled) == '--changed wolfi/recipes/dracut.yaml'

    # A seed with a recipe's main package but not its subpackage builds that recipe.
    (repo / 'wolfi/recipes/appstream.yaml').write_text(
        'package:\n  name: appstream\n  version: "1.0"\n  epoch: 0\n'
        'subpackages:\n  - name: ${{package.name}}-dev\n'
    )
    git('add', 'wolfi/recipes/appstream.yaml')
    git('commit', '-m', 'add a subpackage')
    c_sub = git('rev-parse', 'HEAD')
    assert run_plan('push', '1', c_sub) == '--changed wolfi/recipes/appstream.yaml'

    # The complete seed builds nothing.
    (repo / 'wolfi/packages/x86_64/appstream-dev-1.0-r0.apk').write_bytes(b'apk')
    assert run_plan('push', '1', c_sub) == 'none'

    # A failure of order.py fails the step; it is not an empty list.
    (repo / 'wolfi/recipes/broken.yaml').write_text('package:\n  name: other\n  version: "1.0"\n')
    with pytest.raises(subprocess.CalledProcessError):
        run_plan('push', '1', c_sub)


def _run_publish_check(tmp_path, apks, recipe_name='foo'):
    """Run the completeness check from wolfi-publish.yml, without the step's gh calls."""
    workflow = yaml.safe_load((REPO / '.github/workflows/wolfi-publish.yml').read_text())
    scripts = [s['run'] for job in workflow['jobs'].values() for s in job['steps']
               if s.get('name') == "Take the packages main's run built for this commit"]
    assert len(scripts) == 1
    start, end = "python3 - <<'PY'\n", '\nPY\n'
    assert scripts[0].count(start) == 1
    body = scripts[0].split(start)[1]
    assert body.count(end) == 1
    check = 'set -euo pipefail\n' + start + body.split(end)[0] + end

    (tmp_path / 'wolfi/scripts').mkdir(parents=True)
    (tmp_path / 'wolfi/recipes').mkdir()
    (tmp_path / 'wolfi/packages/x86_64').mkdir(parents=True)
    shutil.copy2(ROOT / 'scripts/order.py', tmp_path / 'wolfi/scripts/order.py')
    (tmp_path / 'wolfi/recipes/foo.yaml').write_text(yaml.safe_dump({
        'package': {'name': recipe_name, 'version': '1.1', 'epoch': 2},
        'subpackages': [{'name': '${{package.name}}-dev'}],
    }))
    for apk in apks:
        (tmp_path / 'wolfi/packages/x86_64' / apk).write_bytes(b'apk')
    return subprocess.run(['bash', '-c', check], cwd=tmp_path, capture_output=True, text=True)


def test_wolfi_publish_check_passes_on_exact_match(tmp_path):
    res = _run_publish_check(tmp_path, ['foo-1.1-r2.apk', 'foo-dev-1.1-r2.apk'])
    assert res.returncode == 0, res.stderr
    assert '2 packages' in res.stdout


@pytest.mark.parametrize('apks, named', [
    (['foo-dev-1.1-r2.apk'], ['foo-1.1-r2.apk']),
    (['foo-1.1-r2.apk'], ['foo-dev-1.1-r2.apk']),
    (['foo-1.1-r2.apk', 'foo-dev-1.1-r2.apk', 'foo-1.2-r0.apk'], ['foo-1.2-r0.apk']),
    # Both lists are reported, not only the first.
    (['foo-1.1-r2.apk', 'deleted-1.0-r0.apk'], ['foo-dev-1.1-r2.apk', 'deleted-1.0-r0.apk']),
], ids=['missing-main', 'missing-subpackage', 'extra', 'missing-and-extra'])
def test_wolfi_publish_check_fails_and_names_the_packages(tmp_path, apks, named):
    res = _run_publish_check(tmp_path, apks)
    assert res.returncode != 0
    reported = [w for w in res.stderr.split() if w.endswith('.apk')]
    assert sorted(reported) == sorted(named)


def test_wolfi_publish_check_fails_when_order_fails(tmp_path):
    res = _run_publish_check(tmp_path, ['foo-1.1-r2.apk', 'foo-dev-1.1-r2.apk'], recipe_name='other')
    assert res.returncode != 0
    assert 'must match the file name' in res.stderr


def test_tuna_desktop_ships_the_greeter():
    # The tuna-greeter hook needs these from the wolffish tuna flavor's package (#1575).
    doc = yaml.safe_load((ROOT / 'recipes/tuna-desktop.yaml').read_text())
    steps = {s.get('name'): s.get('runs', '') for s in doc['pipeline']}
    for crate in ('tuna-x11-frames', 'tuna-greeter'):
        assert f'-p {crate}' in steps['build']
    test_runs = '\n'.join(s['runs'] for s in doc['test']['pipeline'])
    for path in ('usr/lib/systemd/user/tuna-greeter.service',
                 'usr/share/tuna-desktop/greeter/gnome-login.session.conf'):
        assert path in steps['install']
        assert f'test -f /{path}' in test_runs
    for binary in ('tuna-x11-frames', 'tuna-greeter'):
        assert binary in steps['install'].split('; do')[0].split()
        assert binary in test_runs.split('; do')[0].split()
    # The test block checks the version the recipe builds.
    assert f"grep -F {doc['vars']['tag'].removeprefix('v')}" in test_runs
