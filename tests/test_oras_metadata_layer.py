"""The rpm ORAS image leads with a repodata-only layer (utah-packages' contract).

projectbluefin/utah-packages publishes its repository as two layers:
layers[0] is repository/repodata only, layers[1] is the whole tree with the
repodata repeated. A consumer can resolve dependencies from the leading
few-MB layer without pulling the payload (the hummingbird tree is several GB),
and /repository still bind-mounts whole. The hummingbird ORAS lane publishes
that shape, and extract() verifies it as strictly as the single layer.
"""
import importlib.util
import json
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('distribution', ROOT / 'scripts/oras_distribution.py')
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


@pytest.fixture
def tree(tmp_path):
    repo = tmp_path / 'repo'
    for name in ['build-chain/a-1-1.x86_64.rpm', 'b-1-1.noarch.rpm',
                 'repodata/repomd.xml', 'repodata/repomd.xml.asc', 'repodata/x-primary.xml.gz']:
        p = repo / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(name.encode() * 50)
    return repo


def manifest_of(layout):
    desc = json.loads((layout / 'index.json').read_text())['manifests'][0]
    return desc, json.loads(d.read_blob(layout, desc, d.MANIFEST))


def members(layout, layer):
    with tarfile.open(layout / 'blobs' / 'sha256' / layer['digest'].split(':')[1]) as archive:
        return sorted(m.name for m in archive)


def test_rpm_image_leads_with_repodata_then_the_whole_tree(tree, tmp_path):
    selected = d.scope('rpm', 'hummingbird-x86_64', 'x86_64')
    layout = tmp_path / 'layout'
    identity = d.prepare(tree, layout, selected, metadata_layer=True)
    _, manifest = manifest_of(layout)
    head, body = manifest['layers']
    assert members(layout, head) == ['repository/repodata/repomd.xml',
                                     'repository/repodata/repomd.xml.asc',
                                     'repository/repodata/x-primary.xml.gz']
    assert set(members(layout, head)) < set(members(layout, body))
    assert len(members(layout, body)) == 5
    out = tmp_path / 'out'
    d.extract(layout, identity, out, selected)
    for p in tree.rglob('*'):
        if p.is_file():
            assert (out / p.relative_to(tree)).read_bytes() == p.read_bytes()
    # Deterministic, like the single layer.
    assert d.prepare(tree, tmp_path / 'again', selected, metadata_layer=True) == identity


def test_metadata_layer_needs_repodata_and_rpm(tree, tmp_path):
    (tree / 'repodata').rename(tmp_path / 'moved')
    with pytest.raises(ValueError, match='repodata'):
        d.prepare(tree, tmp_path / 'l1', d.scope('rpm', 'x', 'x86_64'), metadata_layer=True)
    with pytest.raises(ValueError, match='rpm'):
        d.prepare(tree, tmp_path / 'l2', d.scope('deb', 'x', 'x86_64'), metadata_layer=True)


def _forge(layout, tmp_path, head_files):
    """Replace layers[0] with a tar of head_files and re-point the manifest."""
    desc, manifest = manifest_of(layout)
    forged = tmp_path / 'forged.tar'
    with tarfile.open(forged, 'w', format=tarfile.PAX_FORMAT) as archive:
        for name, data in head_files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, __import__('io').BytesIO(data))
    data = forged.read_bytes()
    head = d.blob(layout, data, d.LAYER)
    manifest['layers'][0] = head
    config = json.loads(d.read_blob(layout, manifest['config'], d.CONFIG))
    config['rootfs']['diff_ids'][0] = head['digest']
    manifest['config'] = d.blob(layout, d.encoded(config), d.CONFIG)
    new = d.blob(layout, d.encoded(manifest), d.MANIFEST)
    (layout / 'index.json').write_bytes(d.encoded({'schemaVersion': 2, 'manifests': [new]}))
    return new['digest']


@pytest.mark.parametrize('head', [
    {'repository/build-chain/a-1-1.x86_64.rpm': b'payload'},
    {'repository/repodata/repomd.xml': b'not what the tree serves'},
    {'repository/repodata/repomd.xml': b'repodata/repomd.xml' * 50},
])
def test_a_metadata_layer_that_disagrees_with_the_tree_is_refused(tree, tmp_path, head):
    selected = d.scope('rpm', 'hummingbird-x86_64', 'x86_64')
    layout = tmp_path / 'layout'
    d.prepare(tree, layout, selected, metadata_layer=True)
    identity = _forge(layout, tmp_path, head)
    with pytest.raises(ValueError, match='metadata layer'):
        d.extract(layout, identity, tmp_path / 'out', selected)
    assert not (tmp_path / 'out').exists()


def test_two_layers_are_refused_for_other_formats(tree, tmp_path):
    rpm = d.scope('rpm', 'x', 'x86_64')
    layout = tmp_path / 'layout'
    identity = d.prepare(tree, layout, rpm, metadata_layer=True)
    deb_labels = d.scope('deb', 'x', 'x86_64')
    with pytest.raises(ValueError):
        d.extract(layout, identity, tmp_path / 'out', deb_labels)
