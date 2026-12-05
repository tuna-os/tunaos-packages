"""The served-NVR skip must compute the NVR of a package the spec BUILDS.

`check_package_exists` asks `rpmspec` for the spec's NVR and skips the build
when the local repo holds it or the published index serves it. Plain
`rpmspec -q` lists every package the spec DECLARES, and its first line is the
source-named main package. python-flit-core, pytz, pycairo, rust-fd-find,
kf6, dejavu-fonts and dozens more declare that package with no %files, so it
is never built and never served: the computed NVR
(python-flit-core-4.0.2-1.bfin1) can never match what the index serves
(python3-flit-core-4.0.2-1.bfin1).

Hummingbird publish legs 47127548299, 47198377771, 47260588772, 47312932755
and 47407295561 each rebuilt the same 46 already-served sources for exactly
this reason, and burned the 4.5 h chain budget in layer-00..03 every time.
`--builtrpms` lists only packages that produce an RPM.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "scripts/lib/build-chain/sources.sh"

# The shape of Fedora's python-flit-core.spec: a source-named main package
# with no %files, and one built subpackage under another name.
SPEC = """\
Name:           python-demo
Version:        1.0
Release:        1%{?dist}
Summary:        demo
License:        MIT
BuildArch:      noarch

%description
demo

%package -n python3-demo
Summary:        demo

%description -n python3-demo
demo

%files -n python3-demo
"""


def _check_body() -> str:
    src = SOURCES.read_text()
    start = src.index("check_package_exists() {")
    end = src.index("\n}\n", start)
    return "\n".join(line for line in src[start:end].splitlines()
                     if not line.lstrip().startswith("#"))


def test_the_skip_check_queries_built_packages_only():
    body = _check_body()
    assert "rpmspec -q --builtrpms" in body, (
        "check_package_exists must query --builtrpms: plain `rpmspec -q` "
        "names a %files-less main package that is never served, so every "
        "leg rebuilds it")


@pytest.mark.skipif(shutil.which("rpmspec") is None, reason="needs rpmspec")
def test_builtrpms_names_the_package_the_index_serves(tmp_path):
    spec = tmp_path / "python-demo.spec"
    spec.write_text(SPEC)

    def first(*flags: str) -> str:
        out = subprocess.run(
            ["rpmspec", "-q", *flags, str(spec), "--define", "dist .bfin1",
             "--queryformat", "%{NAME}-%{VERSION}-%{RELEASE}\n"],
            check=True, capture_output=True, text=True).stdout
        return out.splitlines()[0]

    # What the skip used to compare: a package that never exists.
    assert first() == "python-demo-1.0-1.bfin1"
    # What it compares now: the RPM the build produces and the index serves.
    assert first("--builtrpms") == "python3-demo-1.0-1.bfin1"
