#!/usr/bin/env python3
"""Plan the sibling packages one Alma cell needs for its install check.

A recipe opts in with `ci.alma_candidate`. The plan covers the factory recipes
its runtime dependencies name, with everything those need to build and install.
run-alma-recipe-chain.py then builds the plan. Nothing here can publish.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_contract  # noqa: E402
from tideforge_compiler import cell_alma_candidate, load_yaml  # noqa: E402

spec = importlib.util.spec_from_file_location('alma_cell_chain', HERE / 'alma-recipe-chain.py')
chain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chain)


def runtime_providers(root, recipe, target):
    """The other recipes that supply this recipe's runtime dependencies."""
    factory = factory_contract.load_contract(root / 'manifests/package-factory.yaml')
    names = {match[1] for item in chain.expressions(recipe, 'runtime', target, factory)
             if (match := chain.NAME.fullmatch(item))}
    providers = set()
    for path in sorted((root / 'packages').glob('*/package.yaml')):
        sibling = load_yaml(path)
        if target in sibling.get('targets', []) and names & chain.declared_providers(sibling):
            providers.add(sibling['name'])
    return sorted(providers - {recipe['name']})


def plan_cell(root, recipe_path, target, architecture, image, revision):
    """The chain plan, or None when the recipe does not ask for a candidate."""
    root = Path(root)
    recipe = load_yaml(root / recipe_path)
    if not cell_alma_candidate(recipe):
        return None
    roots = runtime_providers(root, recipe, target)
    if not roots:
        raise ValueError('ci.alma_candidate is set, but no runtime dependency is a factory package')
    key = chain.digest({
        'engine': 'alma-cell-candidate-v1', 'package': recipe['name'], 'target': target,
        'architecture': architecture, 'sourceRevision': revision, 'requestedRoots': roots})
    document = chain.plan(root, target, architecture, revision, key, roots)
    if document['image'] != image:
        raise ValueError('candidate image differs from the image the cell verifies in')
    if recipe['name'] in document['dependencies']:
        raise ValueError('the package under test must not come from its own candidate repository')
    return document


def run_identity(document):
    """Identity for this run only: no earlier snapshot is read, none is saved."""
    system, architecture, *variant = document['platform'].split('/')
    return {**{field: document[field] for field in
               ('cell', 'sourceRevision', 'actionKey', 'target', 'baseDigest', 'cpuBaseline')},
            'platform': {'os': system, 'architecture': architecture,
                         'variant': variant[0] if variant else None},
            'scope': 'run-local-unpromoted-candidate', 'productionReady': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('recipe', 'target', 'architecture', 'image'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = HERE.parent
    revision = subprocess.check_output(
        ['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    document = plan_cell(root, args.recipe, args.target, args.architecture, args.image, revision)
    if document is None:
        return
    (args.output / 'meta').mkdir(parents=True)
    (args.output / 'plan.json').write_text(json.dumps(document, sort_keys=True, indent=2) + '\n')
    (args.output / 'meta/identity.json').write_text(
        json.dumps(run_identity(document), sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
