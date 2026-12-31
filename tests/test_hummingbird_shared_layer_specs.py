"""Four Rawhide specs cannot build in the Hummingbird buildroot as imported (#1667)."""
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGES = ("rust-dolby_vision", "serd", "srt", "zsh")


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
