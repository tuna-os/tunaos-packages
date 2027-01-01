"""Nothing fetched from a URL is built unless its hash was committed (#1031).

`spectool -g` downloads whatever the spec's URLs serve that day. The staging
code used to verify only the files a package's `sources` named, so a package
with no `sources`, or with one left behind by a version bump, was built and
signed from an archive nobody had ever checked: 116 package directories when
the check was added.

The dynamic tests drive the real shell functions with a fake `spectool`; the
static one keeps new specs from arriving without a `sources` file.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "scripts/lib/build-chain"
RECORDER = ROOT / "scripts/record-source-hashes.sh"

ARCHIVE = "demo-1.tar.xz"
SERVED = b"what the URL serves\n"

# Behaves like rpmdev-spectool for the two calls the build makes: -g writes the
# served bytes unless the file is already there, -l prints the expanded list.
SPECTOOL = """#!/usr/bin/env bash
set -eu
if [[ "$1" == -l ]]; then
    cat "$FAKE_LIST"
    [[ -z "${FAKE_LIST_RC:-}" ]] || { echo "parse error" >&2; exit "$FAKE_LIST_RC"; }
    exit 0
fi
[[ "$1 $2" == "-g -C" ]]
while IFS= read -r line; do
    value="${line#*: }"
    [[ "$value" == *://* ]] || continue
    name="${value##*/}"
    [[ -e "$3/$name" ]] || cp "$FAKE_SERVED" "$3/$name"
done < "$FAKE_LIST"
"""


class Chain:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.package = tmp_path / "repo/src/demo"
        self.package.mkdir(parents=True)
        (self.package / "demo.spec").write_text("Name: demo\n")
        self.build = tmp_path / "build"
        self.calls = tmp_path / "calls"
        self.calls.touch()
        bindir = tmp_path / "bin"
        bindir.mkdir()
        self.tool(bindir / "spectool", SPECTOOL)
        # Every other tool only records that it ran. curl fails, so the
        # lookaside has nothing for this package.
        for name, rc in (("curl", 22), ("podman", 0), ("dnf", 0), ("rpmbuild", 0)):
            self.tool(bindir / name, f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\nexit {rc}\n')
        (tmp_path / "served").write_bytes(SERVED)
        self.env = {
            **os.environ,
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "FAKE_LIST": str(tmp_path / "list"),
            "FAKE_SERVED": str(tmp_path / "served"),
        }
        self.env.pop("RPM_SOURCES_CACHE", None)
        self.declare(f"Source0: https://example.invalid/{ARCHIVE}")

    @staticmethod
    def tool(path: Path, text: str) -> None:
        path.write_text(text)
        path.chmod(0o755)

    def declare(self, *lines: str) -> None:
        (self.tmp / "list").write_text("".join(f"{line}\n" for line in lines))

    def record(self, name: str = ARCHIVE, content: bytes = SERVED) -> None:
        with (self.package / "sources").open("a") as handle:
            handle.write(f"SHA512 ({name}) = {hashlib.sha512(content).hexdigest()}\n")

    def shell(self, body: str) -> subprocess.CompletedProcess[str]:
        script = f"""
            set -euo pipefail
            log() {{ echo "$*"; }}
            err() {{ echo "ERROR: $*" >&2; }}
            checks_run_for() {{ return 0; }}
            _keep_failure_logs() {{ cp "$builddir/spectool.log" "{self.tmp}/kept.log"; }}
            WITH_CHECKS=true FORCE=true ALMA_CANDIDATE=false DIST=.el10
            BUILD_IMAGE=image SRPM_BCOND_ARGS=() SPECTOOL_ATTEMPTS=1
            REPO_ROOT="{self.tmp}/repo" LOCAL_REPO="{self.tmp}/local"
            for module in "{MODULES}"/*.sh; do source "$module"; done
            {body}
        """
        return subprocess.run(["bash", "-c", script], env=self.env,
                              capture_output=True, text=True, check=False)

    def prepare(self) -> subprocess.CompletedProcess[str]:
        return self.shell(
            f'prepare_sources "{self.build}" "{self.package}/demo.spec" "{self.package}"')


@pytest.fixture
def chain(tmp_path):
    return Chain(tmp_path)


def test_an_unrecorded_download_fails_and_is_named(chain):
    result = chain.prepare()
    assert result.returncode != 0
    # The log is what a failed leg keeps; stderr is what a person watching sees.
    for said in (result.stderr, (chain.build / "spectool.log").read_text()):
        assert f"demo: {ARCHIVE} is fetched from" in said
        assert "record-source-hashes.sh" in said


def test_a_changelog_the_spec_includes_is_staged(chain):
    """llvm ends in `%include %{_sourcedir}/changelog`, so no SRPM without it (#1688)."""
    chain.record()
    (chain.package / "changelog").write_text("* entry\n")
    result = chain.prepare()
    assert result.returncode == 0, result.stderr
    assert (chain.build / "SOURCES/changelog").read_text() == "* entry\n"


def test_a_stale_sources_file_does_not_cover_the_new_archive(chain):
    chain.record("demo-0.tar.xz")
    result = chain.prepare()
    assert result.returncode != 0
    assert ARCHIVE in result.stderr
    assert "curl" not in chain.calls.read_text(), "fetched an archive the spec does not use"


def test_a_recorded_download_with_the_wrong_hash_fails(chain):
    chain.record(content=b"what was reviewed\n")
    result = chain.prepare()
    assert result.returncode != 0
    assert ARCHIVE in result.stderr


def test_a_recorded_download_passes(chain):
    chain.record()
    result = chain.prepare()
    assert result.returncode == 0, result.stderr
    assert (chain.build / "SOURCES" / ARCHIVE).read_bytes() == SERVED


def test_a_file_committed_beside_the_spec_passes_and_wins(chain):
    chain.declare("Patch0: https://example.invalid/pull/1.patch")
    (chain.package / "1.patch").write_text("committed\n")
    result = chain.prepare()
    assert result.returncode == 0, result.stderr
    assert (chain.build / "SOURCES/1.patch").read_text() == "committed\n"


def test_another_packages_archive_in_the_cache_is_not_this_ones_problem(chain):
    chain.record()
    cache = chain.tmp / "cache"
    cache.mkdir()
    (cache / "other-9.tar.xz").write_text("other\n")
    chain.env["RPM_SOURCES_CACHE"] = str(cache)
    result = chain.prepare()
    assert result.returncode == 0, result.stderr


def test_a_committed_file_does_not_overwrite_its_namesake_in_the_cache(chain):
    """The native backend hard-links the cache into SOURCES, so copying the
    committed file over the link must replace it, not write through it (#1531)."""
    chain.record()
    chain.declare(f"Source0: https://example.invalid/{ARCHIVE}", "Patch0: fix.patch")
    (chain.package / "fix.patch").write_text("committed\n")
    cache = chain.tmp / "cache"
    cache.mkdir()
    (cache / "fix.patch").write_text("cached\n")
    chain.env["RPM_SOURCES_CACHE"] = str(cache)
    # The build directory must share the cache's filesystem to be hard-linked.
    chain.env["TMPDIR"] = str(chain.tmp)
    chain.tool(chain.tmp / "bin/rpmbuild",
               f'#!/bin/sh\ncp "${{3#_topdir }}/SOURCES/fix.patch" "{chain.tmp}/built.patch"\n')
    chain.shell('build_package_native src/demo ""')
    assert (chain.tmp / "built.patch").read_text() == "committed\n"
    assert (cache / "fix.patch").read_text() == "cached\n"


def test_a_line_for_the_other_architecture_is_not_fetched(chain):
    """src/deps/yq picks its Source by %ifarch and records both archives."""
    chain.record()
    chain.record("demo-arm64.tar.gz")
    result = chain.prepare()
    assert result.returncode == 0, result.stderr
    assert "curl" not in chain.calls.read_text()


def test_a_source_list_that_cannot_be_read_fails(chain):
    chain.record()
    chain.env["FAKE_LIST_RC"] = "1"
    result = chain.prepare()
    assert result.returncode != 0
    for said in (result.stderr, (chain.build / "spectool.log").read_text()):
        assert "cannot list the sources of demo" in said
        assert "parse error" in said


@pytest.mark.parametrize("backend, builder", [
    ("podman", "podman"), ("mock", "podman"), ("native", "rpmbuild"),
])
@pytest.mark.parametrize("call", ["{}", "if {}; then :; else exit 1; fi"],
                         ids=["first-pass", "retry"])
def test_every_backend_stops_before_building(chain, backend, builder, call):
    """The retry pass calls the backend from an `if`, where `set -e` is off, so
    a staging failure there must be returned and not merely raised."""
    result = chain.shell(call.format(f'build_package_{backend} src/demo ""'))
    assert result.returncode != 0
    assert ARCHIVE in result.stderr
    assert f"{builder} " not in chain.calls.read_text()
    if backend != "native" and call != "{}":
        assert ARCHIVE in (chain.tmp / "kept.log").read_text()


@pytest.mark.parametrize("value, name", [
    ("https://h/a/x-1.tar.gz", "x-1.tar.gz"),
    ("https://h/archive/1.tar.gz#/x-1.tar.gz", "x-1.tar.gz"),
    ("https://h/x-1.tar.gz?inline=false", "x-1.tar.gz"),
    ("local.patch", "local.patch"),
])
def test_names_follow_spectool(chain, value, name):
    assert chain.shell(f"source_url_basename '{value}'").stdout == f"{name}\n"


def recorder(chain, url: str, served_sums: str | None) -> subprocess.CompletedProcess[str]:
    """Run the recorder with rpmspec and curl faked; nothing is in Fedora."""
    bindir = chain.tmp / "bin"
    chain.tool(bindir / "rpmspec", f'#!/bin/sh\necho "Source0: {url}"\n')
    sums = chain.tmp / "sums"
    sums.write_text(served_sums or "")
    chain.tool(bindir / "curl", f"""#!/usr/bin/env bash
out=/dev/stdout; url="${{!#}}"
while (($#)); do [[ "$1" == -o ]] && out="$2"; shift; done
case "$url" in
    *src.fedoraproject.org*) exit 22 ;;
    *.sha256sum) cat "{sums}" ;;
    *) cat "{chain.tmp}/served" > "$out" ;;
esac
""")
    return subprocess.run([RECORDER, chain.package], env=chain.env,
                          capture_output=True, text=True, check=False)


def test_the_recorder_replaces_a_stale_line_and_satisfies_the_check(chain):
    chain.record("demo-0.tar.xz")
    result = recorder(chain, f"https://example.invalid/{ARCHIVE}", None)
    assert result.returncode == 0, result.stderr
    assert (chain.package / "sources").read_text() == (
        f"SHA512 ({ARCHIVE}) = {hashlib.sha512(SERVED).hexdigest()}\n")
    assert chain.prepare().returncode == 0


def test_the_recorder_refuses_what_gnome_did_not_publish(chain):
    url = f"https://download.gnome.org/sources/demo/1/{ARCHIVE}"
    result = recorder(chain, url, f"{'0' * 64}  {ARCHIVE}\n")
    assert result.returncode != 0
    assert not (chain.package / "sources").exists()

    good = hashlib.sha256(SERVED).hexdigest()
    assert recorder(chain, url, f"{good}  {ARCHIVE}\n").returncode == 0


def test_every_built_spec_that_fetches_a_url_has_a_sources_file():
    manifests = [*ROOT.glob("build-order*.yml"), *ROOT.glob(".copr/build-order*.yml")]
    built = {
        ROOT / package["path"]
        for manifest in manifests
        for tier in yaml.safe_load(manifest.read_text())["tiers"] or []
        for package in tier.get("packages") or []
        if "path" in package
    }
    # A path that is not in the tree is imported from dist-git at build time,
    # with the `sources` file dist-git has.
    present = [directory for directory in sorted(built) if directory.is_dir()]
    assert len(present) > 100
    url_source = re.compile(r"^Source\d*:\s*(\S+://|%\{url\})", re.MULTILINE | re.IGNORECASE)
    missing = [
        str(directory.relative_to(ROOT))
        for directory in present
        if not (directory / "sources").is_file()
        and any(url_source.search(spec.read_text(errors="replace"))
                for spec in directory.glob("*.spec"))
    ]
    assert not missing, f"run scripts/record-source-hashes.sh on each: {missing}"
