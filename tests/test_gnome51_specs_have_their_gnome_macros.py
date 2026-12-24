"""A GNOME 51 spec may only use a gnome_* macro its buildroot defines (#1527).

Fedora's redhat-rpm-config pulls in gnome-srpm-macros, which defines
%gnome_check_version and three version helpers. EL10 and Alma have no such
package, so libadwaita, gnome-settings-daemon and gnome-session stopped in the
chroot with "Unknown tag: %gnome_check_version". The SRPM step runs in the
Fedora mock-runner image and hid it. mock/gnome-srpm-macros.cfg supplies the
macros to every chroot that is not Fedora's.
"""
from __future__ import annotations

import collections
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MOCK = ROOT / "mock"
SPECS = sorted((ROOT / "src" / "gnome-51").glob("*/*.spec"))
FRAGMENT = MOCK / "gnome-srpm-macros.cfg"
# mock's own pattern (mockbuild/config.py).
INCLUDE = re.compile(r"^\s*include\((.*)\)", re.M)


def gnome51_configs() -> list[str]:
    """Mock configs of every cell whose build order holds a gnome-51 spec."""
    cells = yaml.safe_load((ROOT / "manifests" / "package-builds.yaml").read_text())["native_builds"]
    return sorted({
        cell["mock_config"] for cell in cells
        if cell.get("mock_config")
        and "src/gnome-51/" in (ROOT / cell["manifest"]).read_text(encoding="utf-8")
    })


def load(name: str) -> tuple[dict, list[str]]:
    """(config_opts, distro configs) after mock's textual include."""
    distro: list[str] = []

    def expand(path: Path) -> str:
        content = path.read_text(encoding="utf-8")
        for argument in INCLUDE.findall(content):
            target = argument.strip("'\"")
            if target.startswith("/"):
                distro.append(target)
                body = ""
            else:
                body = expand(MOCK / target)
            # As mock does it: the body is a re.sub TEMPLATE, so a backslash
            # in an included file is rewritten or rejected.
            content = INCLUDE.sub(body, content, count=1)
        return content

    options: dict = {
        "dnf.conf": "[main]\n[fedora]\n[updates]\n", "yum.conf": "", "macros": {},
        "plugin_conf": collections.defaultdict(dict, bind_mount_opts={"dirs": []}),
    }
    exec(compile(expand(MOCK / f"{name}.cfg"), name, "exec"), {"config_opts": options})
    return options, distro


def supplied(name: str) -> set[str]:
    options, _ = load(name)
    return {re.sub(r"^%|\(.*\)$", "", key) for key in options["macros"]}


def undefined_gnome_macros(text: str) -> set[str]:
    """gnome_* macros the spec expands but does not define itself.

    %%name is an escape, and the specs define other gnome_*_version globals.
    """
    text = text.replace("%%", "")
    used = set(re.findall(r"%\{?[?!]*(gnome_\w+)", text))
    return used - set(re.findall(r"^\s*%(?:global|define)\s+(gnome_\w+)", text, re.M))


NON_FEDORA = [name for name in gnome51_configs()
              if not any("/fedora-" in path for path in load(name)[1])]


def test_the_el10_and_alma_cells_are_covered():
    assert {"centos-stream-10-ci-gnome51", "alma10-ci-gnome51",
            "alma10-kitten-ci-gnome51"} <= set(NON_FEDORA)
    assert not any(name.startswith("hummingbird") for name in NON_FEDORA)


def test_the_scan_tells_use_from_escape_and_local_definition():
    text = ("# %%gnome_check_version\n%global gnome_desktop_version 4\n"
            "%gnome_major_version\n%{gnome_desktop_version} %{?gnome_new}\n")
    assert undefined_gnome_macros(text) == {"gnome_major_version", "gnome_new"}


@pytest.mark.parametrize("config", NON_FEDORA)
def test_every_gnome_macro_a_spec_uses_is_supplied(config):
    available = supplied(config)
    missing = {
        spec.stem: sorted(gap) for spec in SPECS
        if (gap := undefined_gnome_macros(spec.read_text(encoding="utf-8")) - available)
    }
    assert not missing, f"mock/{config}.cfg does not define: {missing}"


def test_mock_passes_the_macros_through_unchanged():
    """mock splices the file through re.sub and renders values with Jinja."""
    assert "\\" not in FRAGMENT.read_text(encoding="utf-8")
    for value in load(NON_FEDORA[0])[0]["macros"].values():
        assert not re.search(r"\{[{%#]", value), value


@pytest.mark.skipif(not shutil.which("rpm"), reason="needs rpm")
@pytest.mark.parametrize("version,expected", [
    ("51.0", "51.0|51|51.0"),
    ("1.10.2", "1.10.2|1|1.10"),
    ("51.1~rc", "51.1.rc|51|51.1"),
    ("51~beta", None),    # no minor part
    ("51.0.beta", None),  # must be a tilde
])
def test_the_macros_expand_like_fedoras(tmp_path, version, expected):
    macros = load(NON_FEDORA[0])[0]["macros"]
    # The file mock writes in the chroot, in the same format.
    (tmp_path / ".rpmmacros").write_text(
        "".join(f"{key} {value}\n" for key, value in macros.items()))
    result = subprocess.run(
        ["rpm", "--define", f"version {version}", "--eval",
         "%{gnome_check_version}%{gnome_tarball_version}|%{gnome_major_version}|"
         "%{gnome_major_minor_version}"],
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True, text=True, check=False)
    if expected is None:
        assert result.returncode != 0, result.stdout
    else:
        assert (result.returncode, result.stdout.strip()) == (0, expected), result.stderr
