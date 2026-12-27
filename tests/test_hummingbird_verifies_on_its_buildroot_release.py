"""Hummingbird's install check must run on the Fedora release it builds on.

The buildroot is Fedora 44 (glibc 2.43) and the install check ran on Fedora 43
(glibc 2.42). mutter built there and then could not install: "nothing provides
libm.so.6(GLIBC_2.43)(64bit)" (#1522).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CELLS = [
    cell
    for cell in yaml.safe_load((ROOT / "manifests/package-builds.yaml").read_text())["native_builds"]
    if cell["target"] == "hummingbird"
]


@pytest.mark.parametrize("cell", CELLS, ids=lambda cell: cell["id"])
def test_the_verify_image_is_the_buildroot_release(cell):
    config = (ROOT / "mock" / f"{cell['mock_config']}.cfg").read_text()
    release = re.search(r"^include\('/etc/mock/fedora-(\d+)-", config, re.MULTILINE).group(1)
    assert cell["verify_image"] == f"registry.fedoraproject.org/fedora:{release}"
