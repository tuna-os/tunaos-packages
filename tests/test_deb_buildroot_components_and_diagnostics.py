"""The deb buildroot must not inherit whatever apt components the base ships.

Ubuntu keeps a large share of Debian-synced packages in `universe`.
quickshell needs two of them (libcli11-dev, libcpptrace-dev), and the ubuntu
cell reported `libcpptrace-dev but it is not installable ... [no choices]`
while the same packages installed cleanly on Debian sid in the same run
(32541649752). Pinning the components makes the buildroot independent of the
base image's defaults; on Debian there is no ubuntu.sources and no such
component, so it is a no-op.

The diagnostic exists because `apt-get build-dep` reports an unsatisfiable
dependency as a cascade: one genuinely missing package produces a dozen
"but it is not going to be installed" lines for packages that are fine. That
cost a whole run to interpret, twice. Printing each declared build-dep's
candidate version first names the real one in the same job that fails.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "run-package-factory-cell.sh"


def deb_block() -> str:
    text = RUNNER.read_text(encoding="utf-8")
    start = text.index("  deb)")
    return text[start:text.index("  pkg.tar.zst)", start)]


def test_the_deb_buildroot_pins_apt_components():
    assert "Components: main restricted universe multiverse" in deb_block()


def test_components_are_pinned_before_apt_update():
    """Rewriting sources after `apt-get update` leaves the old index in place,
    so the new component is invisible for this build."""
    block = deb_block()
    assert block.index("Components:") < block.index("apt-get update")


def test_it_edits_only_ubuntus_sources_file():
    """Debian has no universe; guarding on ubuntu.sources keeps this a no-op
    there rather than corrupting a Debian buildroot's sources."""
    block = deb_block()
    assert "/etc/apt/sources.list.d/ubuntu.sources" in block
    assert "if [ -f /etc/apt/sources.list.d/ubuntu.sources ]" in block


def test_build_dep_availability_is_printed_before_resolution():
    block = deb_block()
    assert "build-dependency availability" in block
    # Match the invocation, not the prose: "apt-get build-dep" also appears in
    # the comment explaining why this probe exists, and that comment sits
    # ABOVE the probe.
    assert block.index("build-dependency availability") < block.index("apt-get build-dep -y")


def test_version_gap_pins_follow_the_archive_update_before_build_dep():
    block = deb_block()
    pin_step = block.index("apt-version-gap-pins.sh")
    assert block.rindex("apt-get update") < pin_step
    assert pin_step < block.index("apt-get build-dep -y")
    assert block.index("print_build_dependency_availability", pin_step) > pin_step


def test_a_missing_dependency_is_labelled_not_available():
    """Without an explicit label a missing candidate prints as an empty column
    and reads like a formatting glitch rather than the answer."""
    assert "NOT AVAILABLE" in deb_block()


def test_debhelper_compat_is_excluded_from_the_probe():
    """It is a build-profile token, not an installable package; probing it
    would always print NOT AVAILABLE and train readers to ignore the column."""
    assert "debhelper-compat" in deb_block()


def test_the_deb_container_receives_the_published_index():
    """It did not, and that was the whole bug. PUBLISHED_INDEX was passed to
    the rpm container only, so any deb recipe whose BuildRequires are
    themselves factory-built was unsatisfiable by construction -- quickshell
    needs libcpptrace-dev, which Ubuntu does not ship at all."""
    assert '--env PUBLISHED_INDEX' in deb_block()


def test_each_index_becomes_an_apt_source():
    block = deb_block()
    assert "sources.list.d/tunaos-published-" in block
    assert "deb [signed-by=/keys/tunaos-public.asc] %s" in block


def test_the_published_repo_is_pinned_below_the_distro_default():
    """A buildroot must take every package it can from its own archive. The
    rpm path carries priority=999 for this reason after a served-repo package
    outranked and replaced a base one. apt's default is 500, so the pin has to
    be strictly lower to be a gap-filler rather than an override."""
    import re
    block = deb_block()
    published_pins = re.findall(
        r"Package: \*\\nPin: origin .*?\\nPin-Priority: (\d+)", block
    )
    priorities = [int(priority) for priority in published_pins]
    assert priorities, block
    assert all(p < 500 for p in priorities), priorities


def test_version_gap_pin_targets_source_after_archive_candidate_check(tmp_path):
    """Only raise a published source when its archive candidate misses."""
    import os
    import subprocess

    helper = ROOT / "scripts" / "apt-version-gap-pins.sh"
    source = tmp_path / "source"
    (source / "debian").mkdir(parents=True)
    (source / "debian" / "control").write_text(
        "Source: vala\n"
        "Build-Depends: valac (>= 0.56.19)\n",
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "apt-cache-calls"
    apt_cache = bin_dir / "apt-cache"
    apt_cache.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' \"$*\" >> \"$APT_CACHE_CALLS\"\n"
        "case \"$1\" in\n"
        "  policy) printf 'valac:\\n  Candidate: 0.56.18-7\\n' ;;\n"
        "  madison) printf 'valac | 0.56.19-1+tuna1 | "
        "http://127.0.0.1:8735/tideforge/ubuntu ./ Packages\\n' ;;\n"
        "  show) printf 'Package: valac\\nVersion: 0.56.19-1+tuna1\\n"
        "Source: vala (0.56.19-1)\\n\\n' ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    apt_cache.chmod(0o755)
    dpkg = bin_dir / "dpkg"
    dpkg.write_text(
        "#!/bin/sh\n"
        "printf 'dpkg %s\\n' \"$*\" >> \"$APT_CACHE_CALLS\"\n"
        "case \"$2\" in\n"
        "  0.56.18-7) exit 1 ;;\n"
        "  0.56.19-*) exit 0 ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    dpkg.chmod(0o755)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "APT_CACHE_CALLS": str(calls),
            "APT_PREFERENCES_DIR": str(tmp_path / "preferences"),
            "PUBLISHED_INDEX": "http://127.0.0.1:8735/tideforge/ubuntu/",
        }
    )

    result = subprocess.run(
        ["bash", str(helper), str(source)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )

    preference = tmp_path / "preferences" / "tunaos-version-gap-vala.pref"
    assert preference.read_text(encoding="utf-8") == (
        "Package: src:vala\n"
        'Pin: origin "127.0.0.1"\n'
        "Pin-Priority: 600\n\n"
    )
    assert "Wrote version-gap apt pin:" in result.stdout
    assert "Package: valac\n" not in preference.read_text(encoding="utf-8")
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "policy valac",
        "dpkg --compare-versions 0.56.18-7 >= 0.56.19",
        "madison valac",
        "dpkg --compare-versions 0.56.19-1+tuna1 >= 0.56.19",
        "show valac=0.56.19-1+tuna1",
    ]

    apt_cache.write_text(
        apt_cache.read_text(encoding="utf-8").replace(
            "Candidate: 0.56.18-7", "Candidate: 0.56.19-2"
        ),
        encoding="utf-8",
    )
    calls.write_text("", encoding="utf-8")
    env["APT_PREFERENCES_DIR"] = str(tmp_path / "satisfied-preferences")
    satisfied = subprocess.run(
        ["bash", str(helper), str(source)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert satisfied.stdout == ""
    assert not (tmp_path / "satisfied-preferences").exists()
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "policy valac",
        "dpkg --compare-versions 0.56.19-2 >= 0.56.19",
    ]


def test_the_sources_are_written_before_the_refreshing_apt_update():
    """An apt source added after the last `apt-get update` is invisible for
    this build -- the index is never fetched.

    This asserted `< block.index("apt-get update")`, the FIRST one, back when
    there was only one. There are two now: the buildroot has to update once to
    install ca-certificates before it can fetch an HTTPS index at all, then
    again to read the indexes themselves. Against the first update the
    invariant is now false, and the correct one is about the last.
    """
    block = deb_block()
    assert block.index("sources.list.d/tunaos-published-") < block.rindex("apt-get update")


def test_the_pin_targets_the_index_host_not_a_hardcoded_one():
    """published_index is per-target and may move; a literal hostname would
    silently stop pinning and let the repo outrank the distro archive."""
    assert "published_host" in deb_block()


# ---------------------------------------------- the indexes are served over TLS


def test_ca_certificates_is_installed_before_the_published_indexes_are_added():
    """The published indexes are HTTPS, so a buildroot with no CA bundle
    cannot fetch them -- and apt calls that a WARNING and exits 0:

        W: Failed to fetch https://repo.tunaos.org/tideforge/ubuntu/./InRelease
           SSL connection failed: certificate verify failed

    The cell then failed a hundred lines later at `libcpptrace-dev
    NOT AVAILABLE`, which points at the recipe rather than at the buildroot,
    and cost a full publish-and-rebuild round to see. The Ubuntu archive
    itself is plain HTTP, which is why every other dependency resolved and
    hid this.
    """
    block = deb_block()
    assert block.index("ca-certificates") < block.index("tunaos-published")


def test_the_index_is_refreshed_after_being_added():
    """Writing a source without a following update leaves it unread, which
    would make the reordering above pointless."""
    block = deb_block()
    assert block.index("tunaos-published") < block.rindex("apt-get update")


def test_an_unfetchable_published_index_fails_the_cell():
    """apt exits 0 when a source cannot be fetched, so silence is not proof.
    A declared index that cannot be read is a buildroot fault and has to be
    reported as one, not as an unexplained missing dependency later."""
    block = deb_block()
    assert "Failed to fetch" in block
    assert block.index("Failed to fetch") < block.index("apt-get build-dep -y")


def test_published_index_update_is_retried_and_error_is_gated_on_the_index():
    """A distro-archive hiccup must not be reported as a published-index
    fault: the message is gated on a failing line matching PUBLISHED_INDEX."""
    block = deb_block()
    assert "published_attempt" in block and "-ge 3" in block
    gate = block.index("grep -qF -f /tmp/apt-published-patterns")
    index_error = block.index("The buildroot cannot see factory-built packages")
    archive_error = block.index("the distro archive could not be fetched")
    assert gate < archive_error < index_error
    assert block.index("published_failed=1") < index_error


def test_deb_path_maps_published_index_through_the_ghcr_shim_before_apt_sources():
    """repo.tunaos.org is gone; the deb cell must read tideforge/ubuntu via the
    local shim, resolved on the host before the container writes apt sources."""
    block = deb_block()
    assert "ghcr-repo-shim.sh" in block
    assert block.index("ghcr-repo-shim.sh") < block.index("docker run")
    assert "--network host" in block
    assert block.index("ghcr-repo-shim.sh") < block.index("tunaos-published-")


def test_shim_maps_tideforge_ubuntu_index():
    import subprocess
    out = subprocess.run(
        ["bash", str(ROOT / "scripts" / "ghcr-repo-shim.sh"), "map",
         "http://example.invalid/x/"],
        capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    assert out == "http://example.invalid/x/"  # non-tunaos URLs untouched
    routes = (ROOT / "workers" / "wrangler.toml").read_text()
    assert '"tideforge/ubuntu/"' in routes


def test_apt_pin_host_drops_the_shim_port():
    """The shim URL is http://127.0.0.1:8735/...; an apt `Pin: origin` with a
    port never matches, which would leave the published repo at priority 500
    instead of 100 and let it outrank the distro archive."""
    import subprocess
    block = deb_block()
    line = next(ln for ln in block.splitlines() if "published_host=" in ln)
    expr = line.split('sed -E "', 1)[1].split('")', 1)[0].replace("\\\\", "\\")
    out = subprocess.run(["sed", "-E", expr], input="http://127.0.0.1:8735/tideforge/ubuntu/",
                         capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    assert out == "127.0.0.1"
    out = subprocess.run(["sed", "-E", expr], input="https://repo.tunaos.org/tideforge/ubuntu/",
                         capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    assert out == "repo.tunaos.org"


def test_build_dep_failure_diagnostics_run_only_after_a_failure(tmp_path):
    import os
    import subprocess

    text = RUNNER.read_text(encoding="utf-8")
    start = text.index("        apt_preferences_dir=${APT_PREFERENCES_DIR:-/etc/apt/preferences.d}")
    end = text.index('        if [ "$NATIVE_DEB_SOURCE"', start)
    failure_handler = text[start:end]

    workdir = tmp_path / "work"
    (workdir / "debian").mkdir(parents=True)
    (workdir / "debian" / "control").write_text(
        "Source: vala\n"
        "Build-Depends: valac (>= 0.56.19), valac-0.56-vapi\n"
        "\nPackage: vala\n",
        encoding="utf-8",
    )
    preferences = tmp_path / "preferences"
    preferences.mkdir()
    (preferences / "tunaos-version-gap-vala.pref").write_text(
        'Package: src:vala\nPin: origin "example.test"\nPin-Priority: 600\n',
        encoding="utf-8",
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "calls"
    apt_get = bindir / "apt-get"
    apt_get.write_text(
        "#!/bin/sh\n"
        'printf "apt-get %s\\n" "$*" >> "$CALLS"\n'
        'exit "$APT_GET_STATUS"\n',
        encoding="utf-8",
    )
    apt_get.chmod(0o755)
    apt_cache = bindir / "apt-cache"
    apt_cache.write_text(
        "#!/bin/sh\n"
        'printf "apt-cache %s\\n" "$*" >> "$CALLS"\n'
        'case "$1" in\n'
        '  policy) printf "Policy for %s\\n" "$2" ;;\n'
        "  dumpavail) cat <<'PACKAGES'\n"
        "Package: valac\nSource: vala (0.56.19-1)\n\n"
        "Package: valac-0.56-vapi\nSource: vala\n\n"
        "Package: unrelated\nSource: other-source\n"
        "PACKAGES\n"
        "    ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    apt_cache.chmod(0o755)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bindir}:{env['PATH']}",
            "CALLS": str(calls),
            "APT_PREFERENCES_DIR": str(preferences),
        }
    )

    def run(status: int):
        calls.write_text("", encoding="utf-8")
        run_env = {**env, "APT_GET_STATUS": str(status)}
        return subprocess.run(
            ["bash", "-c", "set -euo pipefail\n" + failure_handler],
            cwd=workdir,
            env=run_env,
            capture_output=True,
            text=True,
        )

    success = run(0)
    assert success.returncode == 0
    assert "tunaos-version-gap-vala.pref" not in success.stderr
    assert calls.read_text(encoding="utf-8").splitlines() == [
        "apt-get build-dep -y --no-install-recommends " + str(workdir)
    ]

    failure = run(37)
    assert failure.returncode == 37
    assert 'Pin: origin "example.test"' in failure.stderr
    assert "Policy for valac" in failure.stderr
    assert "Policy for valac-0.56-vapi" in failure.stderr
    assert "Policy for unrelated" not in failure.stderr
    failure_calls = calls.read_text(encoding="utf-8").splitlines()
    assert failure_calls[0] == "apt-get build-dep -y --no-install-recommends " + str(workdir)
    assert "apt-cache dumpavail" in failure_calls
    assert "apt-cache policy valac" in failure_calls
    assert "apt-cache policy valac-0.56-vapi" in failure_calls
