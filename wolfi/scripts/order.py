#!/usr/bin/env python3
"""Build order of wolfi/recipes/: a topological sort over the names each recipe makes.

A recipe depends on another when its environment.contents.packages or
dependencies.runtime names a package or subpackage that the other recipe makes.
Everything else comes from Wolfi. A cycle is an error, not a guess.

  order.py                      every recipe, dependencies first
  order.py --changed a.yaml ... the changed recipes, every recipe that needs them, and the
                                in-repo recipes all of those build on
  order.py --seeded --changed … the same without the recipes they build on: a seed repository
                                (main's last green build) already has those
"""
import argparse
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent / 'recipes'


def load():
    recipes = {}
    for path in sorted(ROOT.glob('*.yaml')):
        doc = yaml.safe_load(path.read_text())
        name = doc['package']['name']
        if name != path.stem:
            sys.exit(f'{path}: package.name {name!r} must match the file name')
        subpackages = doc.get('subpackages', [])
        makes = {name} | {s['name'].replace('${{package.name}}', name) for s in subpackages}
        needs = set(doc.get('environment', {}).get('contents', {}).get('packages', []))
        needs |= set(doc['package'].get('dependencies', {}).get('runtime', []))
        recipes[name] = (makes, {n.split('=')[0].split('~')[0] for n in needs})
    maker = {m: r for r, (makes, _) in recipes.items() for m in makes}
    return {r: sorted({maker[n] for n in needs if n in maker} - {r})
            for r, (_, needs) in recipes.items()}


def topo(graph):
    order, state = [], {}

    def visit(n, path):
        if state.get(n) == 'done':
            return
        if state.get(n) == 'open':
            sys.exit('dependency cycle: ' + ' -> '.join(path + [n]))
        state[n] = 'open'
        for d in graph[n]:
            visit(d, path + [n])
        state[n] = 'done'
        order.append(n)

    for n in sorted(graph):
        visit(n, [])
    return order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--changed', nargs='*', help='recipe files or names that changed')
    ap.add_argument('--seeded', action='store_true',
                    help='with --changed: do not add the recipes they build on')
    a = ap.parse_args()
    graph = load()
    order = topo(graph)
    if a.changed is not None:
        want = {pathlib.Path(c).stem for c in a.changed} & set(graph)
        grew = True
        while grew:
            grew = False
            for r, deps in graph.items():
                if r not in want and want & set(deps):
                    want.add(r)
                    grew = True
        need = set(want)
        stack = [] if a.seeded else list(want)
        while stack:
            for dep in graph[stack.pop()]:
                if dep not in need:
                    need.add(dep)
                    stack.append(dep)
        order = [r for r in order if r in need]
    print('\n'.join(order))


if __name__ == '__main__':
    main()
