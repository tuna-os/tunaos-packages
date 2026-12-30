"""Issue #1631: three xfce dist-git imports did not build on Hummingbird.

libxfce4ui-2.so no longer drags gtk3 and libxfce4util onto the link line, so
xfce-polkit and xfwm4 must link them themselves. Thunar's Catalan Keywords has
an empty value, which desktop-file-install rejects.
"""
import pathlib
import re
import shlex
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"


def spec(name: str) -> str:
    path = ROOT / "src" / "hummingbird" / name / f"{name}.spec"
    return path.read_text(encoding="utf-8").split("\n%changelog")[0]


@pytest.mark.parametrize("name", ["xfce-polkit", "xfwm4", "Thunar"])
def test_built_from_the_vendored_spec(name):
    tiers = yaml.safe_load(ORDER.read_text(encoding="utf-8"))["tiers"]
    entries = [p for t in tiers for p in t["packages"]
               if p["path"] == f"src/hummingbird/{name}"]
    assert entries == [{"path": f"src/hummingbird/{name}"}]


@pytest.mark.parametrize("name, module", [
    ("xfce-polkit", "gtk+-3.0"),
    ("xfwm4", "libxfce4util-1.0"),
])
def test_links_the_library_it_calls(name, module):
    configure = re.search(r"^%configure\b.*$", spec(name), re.M).group(0)
    assert f'LIBS="$(pkg-config --libs {module})"' in configure


def test_thunar_catalan_keywords_have_no_empty_value(tmp_path):
    # The msgstr from thunar 4.20.10's po/ca.po.
    po = tmp_path / "po" / "ca.po"
    po.parent.mkdir()
    po.write_text('msgstr ""\n"en massa;reanomenarcanvi de "\n'
                  '"nom;;thunar;fitxers;carpetes;directori;directoris;"\n',
                  encoding="utf-8")
    prep = spec("Thunar").split("\n%prep\n")[1].split("\n%build")[0]
    fixes = [line for line in prep.splitlines() if line.endswith("po/ca.po")]
    for line in fixes:
        subprocess.run(shlex.split(line), cwd=tmp_path, check=True)
    assert ";;" not in po.read_text(encoding="utf-8")
    assert "nom;thunar;" in po.read_text(encoding="utf-8")
