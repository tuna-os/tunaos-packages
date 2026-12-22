"""An index the lister cannot read must not look like an empty repository.

The chain skips what this script prints. It decompressed only .gz, so a
primary.xml.zst (createrepo_c's default since 1.0) printed nothing and every
served package was rebuilt.
"""
from __future__ import annotations

import gzip
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "list-served-nvrs.py"

_spec = importlib.util.spec_from_file_location("list_served", SCRIPT)
lister = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lister)

PRIMARY = b"""<?xml version="1.0" encoding="UTF-8"?>
<metadata xmlns="http://linux.duke.edu/metadata/common" packages="1">
<package type="rpm"><name>gtk4</name>
<version epoch="0" ver="4.22.1" rel="1.el10"/></package>
</metadata>"""
URL = "https://example.test/repo/"
needs_zstd = pytest.mark.skipif(shutil.which("zstd") is None,
                                reason="the zstd binary is absent")


def zst(data: bytes) -> bytes:
    return subprocess.run(["zstd", "-qc"], input=data, check=True,
                          capture_output=True).stdout


def serve(monkeypatch, suffix: str, body: bytes) -> None:
    repomd = (f'<repomd><data type="primary"><location '
              f'href="repodata/bbb-primary{suffix}"/></data></repomd>').encode()
    monkeypatch.setattr(
        lister, "fetch",
        lambda url: repomd if url.endswith("repomd.xml") else body)


def test_a_gz_primary_is_listed(monkeypatch, capsys) -> None:
    serve(monkeypatch, ".xml.gz", gzip.compress(PRIMARY))
    lister.main([URL])
    assert capsys.readouterr().out == "gtk4-4.22.1-1.el10\n"


@needs_zstd
@pytest.mark.parametrize("binary_only", [False, True])
def test_a_zst_primary_is_listed(monkeypatch, capsys, binary_only) -> None:
    if binary_only:
        for module in ("compression", "compression.zstd", "zstandard"):
            monkeypatch.setitem(sys.modules, module, None)
    serve(monkeypatch, ".xml.zst", zst(PRIMARY))
    lister.main([URL])
    assert capsys.readouterr().out == "gtk4-4.22.1-1.el10\n"


def test_an_unknown_suffix_is_an_error(monkeypatch) -> None:
    serve(monkeypatch, ".xml.zck", PRIMARY)
    with pytest.raises(RuntimeError, match=r"bbb-primary\.xml\.zck"):
        lister.main([URL])


def test_an_unreadable_document_is_an_error(monkeypatch) -> None:
    serve(monkeypatch, ".xml", b"\x28\xb5\x2f\xfd garbage")
    with pytest.raises(RuntimeError, match="unreadable"):
        lister.main([URL])


def test_an_absent_index_prints_nothing_and_exits_zero(tmp_path) -> None:
    """A first publish has nothing served. Run as a script, without
    site-packages: the build job installs no requirements first."""
    run = subprocess.run([sys.executable, "-S", str(SCRIPT), tmp_path.as_uri()],
                         capture_output=True, text=True, check=False)
    assert (run.returncode, run.stdout) == (0, ""), run.stderr


def test_an_absent_primary_prints_nothing(monkeypatch, capsys) -> None:
    serve(monkeypatch, ".xml.zst", b"")
    lister.main([URL])
    assert capsys.readouterr().out == ""
