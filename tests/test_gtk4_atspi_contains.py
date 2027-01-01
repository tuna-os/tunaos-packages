"""AT-SPI `Contains` must test a point against the widget's size (#1629).

GTK compares the point with the widget's origin instead, so a toplevel at 0,0
contains nothing and Orca's mouse review finds no window under the pointer.
This applies the patches of each built gtk4 spec, and of the Ubuntu recipe, to
the upstream method and evaluates the comparison that results.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "gtk/a11y/gtkatspicomponent.c"

# Identical in GTK 4.20.3, 4.21.6 and 4.24.0.
UPSTREAM = """\
      g_variant_get (parameters, "(iiu)", &x, &y, &coordtype);

      gtk_at_spi_translate_coordinates_to_accessible (accessible, coordtype, x, y, &x, &y);

      if (gtk_accessible_get_bounds (accessible, &bounds_x, &bounds_y, &width, &height))
        ret = x >= 0 && x <= bounds_x && y >= 0 && y <= bounds_y;
      else
        ret = FALSE;
"""


def patches(package: Path) -> list[Path]:
    """The patches an RPM spec or a native Debian recipe applies."""
    if (package / "package.yaml").exists():
        recipe = yaml.safe_load((package / "package.yaml").read_text())
        return [ROOT / recipe["outputs"]["deb"]["native_source"]["patch"]["path"]]
    spec = (package / "gtk4.spec").read_text()
    return [package / name for name in re.findall(r"^Patch\d*:\s*(\S+)", spec, re.MULTILINE)]


@pytest.mark.parametrize("package", ["src/gnome-49/gtk4", "src/deps/gtk4", "src/gnome-51/gtk4", "packages/gtk4"])
def test_contains_is_true_inside_a_toplevel_and_false_outside(tmp_path, package):
    spec_dir = ROOT / package
    target = tmp_path / SOURCE
    target.parent.mkdir(parents=True)
    target.write_text(UPSTREAM)

    for patch in patches(spec_dir):
        if SOURCE in patch.read_text():
            subprocess.run(["patch", "-p1", "-i", str(patch)], cwd=tmp_path, check=True)

    expression = re.search(r"ret = (x .*);", target.read_text()).group(1).replace("&&", "and")

    def contains(x: int, y: int) -> bool:
        # A toplevel: origin 0,0, so only its size can bound a point.
        bounds = {"bounds_x": 0, "bounds_y": 0, "width": 1280, "height": 32}
        return eval(expression, {}, {"x": x, "y": y, **bounds})

    assert contains(36, 16)
    assert contains(0, 0)
    assert contains(1280, 32)
    for outside in [(-1, 16), (36, -1), (1281, 16), (36, 33)]:
        assert not contains(*outside), outside
