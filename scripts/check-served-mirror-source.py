#!/usr/bin/env python3
"""Accept a served-mirror source run only if it ORAS-published the cell.

A run's artifacts are only as trusted as the run: this workflow also runs from
other branches, and a failed publish-oras never verified its wave.
"""
import json
import os
import subprocess

WORKFLOW = '.github/workflows/publish-build-chain-rpms.yml'


def check(run, jobs, repository, cell):
    if (run.get('path') or '').split('@')[0] != WORKFLOW:
        raise ValueError(f'the source run is not {WORKFLOW}')
    if run.get('head_branch') != 'main' or run.get('event') != 'workflow_dispatch':
        raise ValueError('the source run is not a dispatch on main')
    if (run.get('head_repository') or {}).get('full_name') != repository:
        raise ValueError(f'the source run is not from {repository}')
    # A matrix job is named "<job> (<first value>, ...)"; the cell id is first.
    names = (f'publish-oras ({cell})', f'publish-oras ({cell}, ')
    found = [j for j in jobs
             if j.get('name') == names[0] or str(j.get('name')).startswith(names[1])]
    if len(found) != 1 or found[0].get('conclusion') != 'success':
        raise ValueError(f'the source run has no successful publish-oras job for {cell}')


def api(*args):
    return subprocess.run(['gh', 'api', *args], capture_output=True, text=True,
                          timeout=120, check=True).stdout


if __name__ == '__main__':
    repo, run_id, cell = (os.environ[k] for k in ('GITHUB_REPOSITORY', 'SOURCE_RUN', 'CELL'))
    if not (run_id.isascii() and run_id.isdigit()):
        raise SystemExit('SOURCE_RUN must be a numeric run ID')
    base = f'repos/{repo}/actions/runs/{run_id}'
    # --jq emits one job per line across every page.
    lines = api('--paginate', f'{base}/jobs?per_page=100', '--jq', '.jobs[] | @json')
    check(json.loads(api(base)), [json.loads(line) for line in lines.splitlines()], repo, cell)
    print(f'run {run_id} published {cell} to ORAS')
