"""Rawhide specs that cannot build in Hummingbird as imported (#1667, #1668)."""
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGES = ("gnome-tweaks", "rust-dolby_vision", "satyr", "serd", "srt", "zsh")


def spec(name):
    return (ROOT / "src/hummingbird" / name / f"{name}.spec").read_text(encoding="utf-8")


def build_requires(name):
    return [line.split(None, 1)[1].strip() for line in spec(name).splitlines()
            if line.startswith("BuildRequires:")]


@pytest.mark.parametrize("name", PACKAGES)
def test_the_build_order_builds_the_reviewed_directory(name):
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text(encoding="utf-8"))
    entries = [p for t in order["tiers"] for p in t["packages"]
               if p["path"] == f"src/hummingbird/{name}"]
    assert entries == [{"path": f"src/hummingbird/{name}"}], "distgit: would re-import over the fix"


def test_dolby_vision_accepts_the_bitvec_helpers_fedora_44_has():
    directory = ROOT / "src/hummingbird/rust-dolby_vision"
    patch = "dolby_vision-relax-bitvec_helpers.diff"
    assert patch in spec("rust-dolby_vision")
    assert '+version = "4.0.1"' in (directory / patch).read_text(encoding="utf-8")


def test_serd_builds_without_the_sphinxygen_documentation():
    assert "-Ddocs=disabled" in spec("serd")
    assert "python-sphinxygen" not in build_requires("serd")
    assert "%{_docdir}" not in spec("serd").split("%changelog")[0]


def test_srt_encrypts_with_openssl_not_the_missing_nettle_compat():
    assert "-DUSE_ENCLIB=openssl-evp" in spec("srt")
    assert "openssl-devel" in build_requires("srt")
    assert not {"gnutls-devel", "nettle3.10-devel"} & set(build_requires("srt"))


def test_zsh_undefines_the_terminfo_newline_macro_before_pcre2():
    directory = ROOT / "src/hummingbird/zsh"
    patch = "zsh-pcre2-undef-newline.patch"
    assert patch in spec("zsh")
    text = (directory / patch).read_text(encoding="utf-8")
    assert "+#undef newline" in text
    assert text.index("+#undef newline") < text.index(" #include <pcre2.h>")


def test_satyr_lets_gcore_attach_to_its_parent_without_skipping_a_test():
    directory = ROOT / "src/hummingbird/satyr"
    patch = "satyr-test-allow-gcore-ptrace.patch"
    assert f"Patch: {patch}" in spec("satyr")
    text = (directory / patch).read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if line.startswith("--- ")] == [
        "--- a/tests/dump_core.c"]
    assert "g_test_skip" not in text
    opt_in = "+    prctl(PR_SET_PTRACER, PR_SET_PTRACER_ANY, 0, 0, 0);"
    assert text.index(opt_in) < text.index("     fork_pid = fork();")


def test_satyr_parses_the_pac_marker_aarch64_gdb_prints():
    directory = ROOT / "src/hummingbird/satyr"
    patch = "satyr-parse-gdb-pac-marker.patch"
    assert f"Patch: {patch}" in spec("satyr")
    lines = (directory / patch).read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if line.startswith("--- ")] == ["--- a/lib/gdb_frame.c"]
    hunk = "\n".join(lines[next(i for i, line in enumerate(lines) if line.startswith("@@")):])
    consume = '+        location->column += sr_skip_string(&local_input, "[PAC] ");'
    assert hunk.index(consume) < hunk.index('         chars = sr_skip_string(&local_input, "in");')


def test_satyr_check_still_runs_the_suite_and_fails_the_build():
    check = spec("satyr").split("\n%check\n", 1)[1].split("\n%if ", 1)[0]
    assert [line.strip() for line in check.splitlines()
            if line and not line.lstrip().startswith("#")] == [
        "make check|| {",
        "cat tests/test-suite.log",
        """find tests/testsuite.dir -name "testsuite.log" -print -exec cat '{}' \\;""",
        "exit 1",
        "}",
    ]


def test_gnome_tweaks_drops_the_empty_keyword_before_the_desktop_file_is_made():
    """desktop-file-validate rejects the `;;` in the pt translation (#1668)."""
    directory = ROOT / "src/hummingbird/gnome-tweaks"
    patch = "gnome-tweaks-pt-empty-keyword.patch"
    assert ["Patch:", patch] in [line.split() for line in spec("gnome-tweaks").splitlines()]
    assert "%autosetup -n %{name}-%{tarball_version} -p1" in spec("gnome-tweaks")
    lines = (directory / patch).read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if line.startswith("--- ")] == ["--- a/po/pt.po"]
    added = [line for line in lines if line.startswith('+"')]
    assert added and not any(";;" in line for line in added)
    assert "desktop-file-validate" in spec("gnome-tweaks")


def test_python_pydantic_is_vendored_without_its_self_referential_core_pin():
    """The wheel pins pydantic-core==2.50.5, which only this source package builds (#1668)."""
    directory = ROOT / "src/hummingbird/python-pydantic"
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text(encoding="utf-8"))
    entries = [p for t in order["tiers"] for p in t["packages"]
               if p["path"] == "src/hummingbird/python-pydantic"]
    assert entries == [{"path": "src/hummingbird/python-pydantic",
                        "build_with": ["rust-jiter0.19", "rust-speedate"]}]
    text = spec("python-pydantic")
    assert "%pyproject_patch_dependency pydantic-core:ignore" in text.split("%prep")[1]
    sources = (directory / "sources").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("Patch:"):
            patch = line.split("/")[-1]
            assert (directory / patch).is_file(), f"{patch} is fetched but not committed"
    assert "pydantic-%{pydantic_version}.tar.gz" in text
    assert "SHA512 (pydantic-2.14.4.tar.gz)" in sources
