"""Issue #1582: brltty's `linuxdoc-tools` cannot be installed on Hummingbird.

It needs tex(latex), and Fedora 44's TeX Live needs ICU 77 while the target has
ICU 78. The vendored spec builds without the linuxdoc manuals and keeps
python3-brlapi, which orca needs.
"""
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = ROOT / "src" / "hummingbird" / "brltty" / "brltty.spec"
ORDER = ROOT / "build-order-hummingbird-desktops.yml"


def without_docs() -> str:
    """The spec body as rpm reads it with the `docs` bcond off."""
    spec = SPEC.read_text(encoding="utf-8").split("\n%changelog")[0]
    assert re.findall(r"^%bcond\w*\s+docs\b.*$", spec, re.M) == ["%bcond docs 0"]
    return re.sub(r"^%if %\{with docs\}$.*?^%endif$", "", spec, flags=re.M | re.S)


def test_brltty_is_built_from_the_vendored_spec():
    tiers = yaml.safe_load(ORDER.read_text(encoding="utf-8"))["tiers"]
    entries = [p for t in tiers for p in t["packages"] if p["path"].endswith("/brltty")]
    assert entries == [{"path": "src/hummingbird/brltty"}]


def test_nothing_needs_linuxdoc_or_its_output():
    code = [line for line in without_docs().splitlines() if not line.startswith("#")]
    needs = r"linuxdoc|pushd Documents$|Manual-(BRLTTY|BrlAPI)|BrlAPIref"
    assert not [line for line in code if re.search(needs, line)]


def test_the_man_pages_and_brlapi_bindings_stay():
    body = without_docs()
    # doxygen is not only for the manuals: `make install` runs it for brlapi_*.3.
    assert re.search(r"^BuildRequires: doxygen$", body, re.M)
    for line in ("%doc %{_mandir}/man3/brlapi_*.3*", "%files -n brlapi",
                 "%files -n python3-brlapi", '%{_sysconfdir}"'):
        assert line in body, line
