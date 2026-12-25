#!/usr/bin/env python3
"""Prevent legacy publication from overwriting an ORAS-admitted cell."""
import json
import os
import re
import subprocess


def live_digest(cell):
    """Current digest of the cell's ORAS tag, or None if it cannot be read."""
    owner = (os.environ.get('GITHUB_REPOSITORY_OWNER') or 'tuna-os').lower()
    try:
        out = subprocess.run(
            ['oras', 'manifest', 'fetch', '--descriptor', f'ghcr.io/{owner}/tunaos-packages:{cell}'],
            capture_output=True, text=True, timeout=60, check=True).stdout
        digest = json.loads(out).get('digest')
    except Exception:
        return None
    return digest if isinstance(digest, str) else None


def validate(cells, transport, enabled, approved, seeds, run_id=''):
    if not isinstance(approved, list) or not all(isinstance(c, str) for c in approved):
        raise ValueError('ORAS_PRODUCTION_CELLS must be a JSON list of cell IDs')
    if transport not in {'r2', 'oras', 'oras-bootstrap', 'served-mirror'}:
        raise ValueError('unknown distribution transport')
    if transport == 'r2':
        admitted = sorted(set(cells) & set(approved))
        if admitted:
            raise ValueError(
                'ORAS-admitted cells cannot be seeded/published from R2; dispatch with '
                'distribution=oras and oras_seeds=' + json.dumps({c: 'sha256:...' for c in admitted})
                + ' (cells: ' + ', '.join(admitted) + ')')
        return
    if transport == 'oras-bootstrap':
        # The one-time seed of an admitted cell that has no image yet. It has
        # no seed by definition; the job itself refuses a cell whose tag exists.
        if enabled != 'true' or len(cells) != 1 or not set(cells) <= set(approved):
            raise ValueError('an ORAS bootstrap needs exactly one admitted cell')
        if seeds:
            raise ValueError('an ORAS bootstrap takes no seed')
        return
    if transport == 'served-mirror':
        # Carries an earlier ORAS run's wave into the served route; no build.
        if enabled != 'true' or not cells or not set(cells) <= set(approved):
            raise ValueError('a served mirror needs ORAS enabled and only admitted cells')
        if seeds:
            raise ValueError('a served mirror takes no seed')
        if not re.fullmatch(r'[0-9]+', run_id):
            raise ValueError('a served mirror needs bootstrap_run, the numeric source run ID')
        return
    if enabled != 'true':
        raise ValueError('ORAS production is not enabled (ORAS_ENABLED must be true)')
    if not set(cells) <= set(approved):
        missing = sorted(set(cells) - set(approved))
        raise ValueError(
            'ORAS production requires explicit admission of every cell; not admitted: '
            + ', '.join(missing) + ' (dispatch it separately with distribution=r2)')
    if not isinstance(seeds, dict) or set(seeds) != set(cells):
        found = {c: live_digest(c) for c in cells}
        msg = ('exactly one seed per selected cell is required; dispatch with oras_seeds='
               + json.dumps({c: d for c, d in found.items() if d}))
        for c, d in found.items():
            if d is None:
                msg += (f'; {c} has no tag or could not be read; use '
                        'distribution=oras-bootstrap if it has never been seeded')
        raise ValueError(msg)
    for seed in seeds.values():
        if not isinstance(seed, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', seed):
            raise ValueError('every seed must be an immutable sha256 digest')


if __name__ == '__main__':
    validate([c.strip() for c in os.environ['CELLS'].split(',') if c.strip()],
             os.environ.get('DISTRIBUTION') or 'r2', os.environ.get('ORAS_ENABLED', ''),
             json.loads(os.environ.get('ORAS_CELLS') or '[]'),
             json.loads(os.environ.get('ORAS_SEEDS') or '{}'),
             os.environ.get('BOOTSTRAP_RUN', ''))
