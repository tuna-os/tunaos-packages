"""An ORAS wave must also reach the GHCR route that image builds read (#1547).

publish-oras writes ghcr.io/<owner>/tunaos-packages:<cell>. The repository that
consumers read is the GHCR_ROUTES artifact, which only the `publish` job
writes. `served-mirror` carries an earlier run's wave there without a build.
"""
import importlib.util
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/publish-build-chain-rpms.yml'
CELL = 'hummingbird-x86_64'
REPO = 'tuna-os/tunaos-packages'


def load(name):
    spec = importlib.util.spec_from_file_location(
        name.replace('-', '_'), ROOT / f'scripts/{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def jobs():
    return yaml.safe_load(WORKFLOW.read_text())['jobs']


def runs(job, distribution, *, dry_run=False, ref='refs/heads/main',
         cancelled=False, **results):
    """Evaluate a job's `if:` for one dispatch. Unnamed needs are skipped."""
    text = jobs()[job]['if'].strip()
    text = text.removeprefix('${{').removesuffix('}}')
    # A job `if:` with no status function gets an implicit success(), which a
    # skipped ancestor turns false: every gate here has to say !cancelled().
    assert '!cancelled()' in text, f'{job} is skipped when any ancestor is'
    text = text.replace('!cancelled()', str(not cancelled))
    text = text.replace('!inputs.dry_run', str(not dry_run))
    text = text.replace('inputs.distribution', repr(distribution))
    text = text.replace('github.ref', repr(ref))
    text = re.sub(r'needs\.([\w-]+)\.result',
                  lambda m: repr(results.get(m[1].replace('-', '_'), 'skipped')), text)
    text = text.replace('&&', ' and ').replace('||', ' or ')
    return eval(' '.join(text.split()))


@pytest.mark.parametrize('distribution,results,expected', [
    ('r2', dict(build='success'), True),
    ('r2', dict(build='failure'), True),  # a partial wave still publishes
    ('oras', dict(build='success', publish_oras='success'), True),
    ('oras', dict(build='failure', publish_oras='success'), True),
    ('oras', dict(build='success', publish_oras='failure'), False),
    ('oras', dict(build='success', publish_oras='cancelled'), False),
    ('oras', dict(build='success'), False),
    ('served-mirror', dict(mirror_source='success'), True),
    ('served-mirror', dict(mirror_source='failure'), False),
    ('served-mirror', dict(), False),
    ('oras-bootstrap', dict(), False),
])
def test_which_waves_reach_the_route(distribution, results, expected):
    assert runs('publish', distribution, plan='success', **results) is expected


def test_the_route_keeps_its_guards():
    ok = dict(plan='success', publish_oras='success', mirror_source='success')
    for distribution in ('r2', 'oras', 'served-mirror'):
        assert not runs('publish', distribution, ref='refs/heads/x', **ok)
        assert not runs('publish', distribution, cancelled=True, **ok)
        assert not runs('publish', distribution, **{**ok, 'plan': 'failure'})
    publish = jobs()['publish']
    assert {'plan', 'build', 'publish-oras', 'mirror-source'} <= set(publish['needs'])
    for step in publish['steps']:
        if step.get('name') in ('Push the repo to GHCR', 'Install cosign'):
            assert step['if'] == '${{ !inputs.dry_run }}'


@pytest.mark.parametrize('distribution,results,expected', [
    ('r2', dict(build='success', publish='success'), True),
    ('r2', dict(build='failure', publish='success'), False),  # as before
    ('r2', dict(build='success', publish='failure'), False),
    ('oras', dict(build='success', publish='success'), True),
    ('served-mirror', dict(publish='success'), True),
    ('served-mirror', dict(publish='failure'), False),
    ('oras', dict(build='success'), False),
])
def test_which_waves_are_verified(distribution, results, expected):
    assert runs('verify', distribution, plan='success', **results) is expected
    assert not runs('verify', distribution, dry_run=True, plan='success', **results)


def test_only_an_r2_run_writes_the_family_image():
    """That tag is the ORAS channel: the route's tree must never replace it."""
    steps = {s.get('name'): s for s in jobs()['publish']['steps']}
    for name in ('Publish the family index as an OCI image', 'Sign the published image'):
        assert steps[name]['if'] == "${{ !inputs.dry_run && inputs.distribution == 'r2' }}"


def test_only_an_r2_run_pulls_the_staging_area():
    """An ORAS or mirrored wave is exactly its publish-rpm artifact."""
    step = next(s for s in jobs()['publish']['steps']
                if s.get('name') == "Pull this cell's RPMs staged in ORAS")
    assert "inputs.distribution == 'r2'" in step['if']


def test_served_mirror_builds_and_seeds_nothing():
    doc = yaml.safe_load(WORKFLOW.read_text())
    trigger = doc.get('on', doc.get(True))
    assert 'served-mirror' in trigger['workflow_dispatch']['inputs']['distribution']['options']
    for job in ('build', 'publish-oras', 'bootstrap-oras'):
        condition = jobs()[job]['if']
        assert ("!= 'served-mirror'" in condition) or job != 'build'
        assert "== 'served-mirror'" not in condition
    assert "inputs.distribution == 'served-mirror'" in jobs()['mirror-source']['if']


def test_only_the_source_job_reads_another_run():
    all_jobs = jobs()
    source = all_jobs['mirror-source']
    assert source['permissions'] == {'contents': 'read', 'actions': 'read'}
    assert 'secrets.' not in str(source)
    for name in ('plan', 'build', 'publish', 'verify', 'publish-oras'):
        assert 'actions' not in all_jobs[name].get('permissions', {})
    steps = source['steps']
    check = next(i for i, s in enumerate(steps)
                 if 'check-served-mirror-source.py' in s.get('run', ''))
    download = next(i for i, s in enumerate(steps)
                    if 'download-artifact' in s.get('uses', ''))
    assert check < download
    assert '${{' not in steps[check]['run']
    assert steps[download]['with']['run-id'] == '${{ inputs.bootstrap_run }}'
    upload = next(s for s in steps if 'upload-artifact' in s.get('uses', ''))
    assert upload['with']['name'] == 'publish-rpm-${{ matrix.id }}'
    assert upload['with']['if-no-files-found'] == 'error'


def test_admission_of_a_served_mirror():
    a = load('validate-oras-admission')
    a.validate([CELL], 'served-mirror', 'true', [CELL], {}, '51771535481')
    for args in [([CELL], '', [CELL], {}, '1'),
                 ([CELL], 'true', [], {}, '1'),
                 ([CELL, 'other'], 'true', [CELL], {}, '1'),
                 ([], 'true', [CELL], {}, '1'),
                 ([CELL], 'true', [CELL], {CELL: 'sha256:' + 'a' * 64}, '1'),
                 ([CELL], 'true', [CELL], {}, ''),
                 ([CELL], 'true', [CELL], {}, '1; true'),
                 ([CELL], 'true', [CELL], {}, '1\n')]:
        cells, *rest = args
        with pytest.raises(ValueError):
            a.validate(cells, 'served-mirror', *rest)


RUN = {'path': '.github/workflows/publish-build-chain-rpms.yml', 'head_branch': 'main',
       'event': 'workflow_dispatch', 'head_repository': {'full_name': REPO}}


def job(name, conclusion='success'):
    return {'name': name, 'conclusion': conclusion}


@pytest.mark.parametrize('name', [
    f'publish-oras ({CELL})', f'publish-oras ({CELL}, hummingbird, x86_64, ubuntu-l...'])
def test_a_good_source_run_is_accepted(name):
    load('check-served-mirror-source').check(RUN, [job(name)], REPO, CELL)


@pytest.mark.parametrize('run,found', [
    ({**RUN, 'path': '.github/workflows/other.yml'}, [job(f'publish-oras ({CELL})')]),
    ({**RUN, 'head_branch': 'feature'}, [job(f'publish-oras ({CELL})')]),
    ({**RUN, 'event': 'pull_request'}, [job(f'publish-oras ({CELL})')]),
    ({**RUN, 'head_repository': {'full_name': 'fork/tunaos-packages'}},
     [job(f'publish-oras ({CELL})')]),
    (RUN, []),
    (RUN, [job(f'publish-oras ({CELL})', 'failure')]),
    (RUN, [job(f'publish-oras ({CELL})', 'skipped')]),
    (RUN, [job(f'publish ({CELL})')]),
    (RUN, [job(f'publish-oras ({CELL}-v3, hummingbird)')]),
])
def test_a_bad_source_run_is_refused(run, found):
    with pytest.raises(ValueError):
        load('check-served-mirror-source').check(run, found, REPO, CELL)
