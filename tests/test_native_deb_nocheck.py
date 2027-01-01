"""Only a native Debian recipe that asks for it builds its binaries with nocheck."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CELL = (ROOT / "scripts/run-package-factory-cell.sh").read_text()


@pytest.mark.parametrize("package, expected", [("gtk4", "1"), ("orca", "0")])
def test_cell_reads_the_option_from_the_recipe(package, expected):
    program = re.search(
        r'native_deb_nocheck="\$\(python3 - "\$recipe" <<\'PY\'\n(.*?)\nPY\n', CELL, re.DOTALL
    )
    assert program, "the deb cell does not read native_source.nocheck"
    recipe = ROOT / "packages" / package / "package.yaml"
    result = subprocess.run(
        [sys.executable, "-", str(recipe)],
        input=program.group(1), capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == expected
    assert '--env NATIVE_DEB_NOCHECK="$native_deb_nocheck"' in CELL


@pytest.mark.parametrize("flag, expected", [("1", "nocheck"), ("0", "")])
def test_cell_sets_nocheck_for_the_binary_build(tmp_path, flag, expected):
    block = re.search(
        r'^ *if \[ "\$NATIVE_DEB_NOCHECK" = 1 \]; then\n.*?^ *fi\n', CELL,
        re.DOTALL | re.MULTILINE,
    )
    assert block, "the binary build ignores NATIVE_DEB_NOCHECK"
    stub = tmp_path / "dpkg-buildpackage"
    stub.write_text('#!/bin/sh\necho "$*|${DEB_BUILD_OPTIONS:-}"\n')
    stub.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "DEB_BUILD_OPTIONS"}
    env.update(NATIVE_DEB_NOCHECK=flag, PATH=f"{tmp_path}:{env['PATH']}")
    result = subprocess.run(
        ["bash", "-euc", block.group(0)], env=env, capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == f"-us -uc -b|{expected}"
