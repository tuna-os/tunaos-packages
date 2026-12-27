"""A Hummingbird wave may fix blockers; it may not add one (#629).

Two things this pins, both measured rather than assumed:

* **Not every unresolved capability is a package to build.**  On 2026-10-24
  the served prefix still answered `libm.so.6(GLIBC_2.44)(64bit)` for
  `libavutil-free`, `libavfilter-free` and `zvbi` -- the Rawhide-buildroot
  leak docs/HUMMINGBIRD-TARGET.md §2 named in September.  The target DOES
  provide `libm.so.6()(64bit)`; what it does not provide is that symbol
  version, so no amount of further building closes it and the build-order
  arithmetic never notices.  `classify()` separates that class (rebuild in
  the target's root) from the capability nothing provides at any version
  (build it), and `rebuild_list()` is the list docs/HUMMINGBIRD-TARGET.md §6
  asked a human to read out of a column.

* **The gate has to run before the bucket hears the answer.**  Publishing is
  `rclone sync` into R2 with no undo, so a wave that makes a desktop
  unresolvable is what consumers get until the next wave.  The check runs on
  the freshly indexed local tree -- the exact bytes about to be synced -- and
  refuses the sync when a desktop lost ground against
  docs/hummingbird-installability-baseline.json.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chk = _load("check_installability", "check-hummingbird-installability.py")
gap = _load("gap_engine", "gap_engine.py")

WORKFLOW = ROOT / ".github" / "workflows" / "publish-build-chain-rpms.yml"
BASELINE = ROOT / "docs" / "hummingbird-installability-baseline.json"


def index(packages: dict[str, dict]) -> dict:
    """A parsed-primary-shaped index from {name: {requires, provides}}."""
    out = {"packages": {}, "provides": {}, "provides_evr": {}, "files": set()}
    for name, spec in packages.items():
        out["packages"][name] = {
            "arch": "x86_64", "evr": "1-1", "srpm": f"{name}-1-1.src.rpm",
            "requires": list(spec.get("requires", [])),
            "requires_versioned": [],
        }
        out["provides"].setdefault(name, set()).add(name)
        for cap in spec.get("provides", []):
            out["provides"].setdefault(cap, set()).add(name)
    return out


CATALOG = {"desktops": {
    "tiny": {"required_packages": ["desktop-shell"],
             "install_packages": ["desktop-shell"]},
}}


def classify(cap: str, provided: list[str]) -> str:
    provides = {name: {"x"} for name in provided}
    return chk.classify(cap, provides, chk.soname_families(provides))


def test_a_symbol_version_the_target_cannot_provide_is_a_rebuild_not_a_build():
    # The live shape: glibc 2.43 provides the library, our package wants 2.44.
    assert classify("libm.so.6(GLIBC_2.44)(64bit)",
                    ["libm.so.6()(64bit)"]) == "abi_symbol"
    # Same shape, other symbol namespaces the leak audit named.
    assert classify("libcrypto.so.3(OPENSSL_4.0)(64bit)",
                    ["libcrypto.so.3()(64bit)"]) == "abi_symbol"


def test_a_soname_nothing_serves_at_that_major_is_a_rebuild_against_what_is_served():
    # openxr-libs/waybar want libjsoncpp.so.26; the base serves .so.25.
    assert classify("libjsoncpp.so.26()(64bit)",
                    ["libjsoncpp.so.25()(64bit)"]) == "abi_soname"


def test_a_capability_no_repository_serves_at_any_version_is_a_package_to_build():
    # libcanberra: nothing anywhere provides the name, so this IS build work.
    assert classify("libcanberra.so.0()(64bit)", ["libm.so.6()(64bit)"]) == "absent"
    # A symbol version whose library is also absent stays build work: samba.
    assert classify("libsmbclient.so.0(SMBCLIENT_0.1.0)(64bit)", []) == "absent"
    # Package-name capabilities are never an ABI question.
    assert classify("poppler-data", []) == "absent"
    assert classify("gstreamer1-plugins-bad-free-libs(x86-64)", []) == "absent"


def test_only_our_own_published_output_lands_on_the_rebuild_list():
    target = index({"glibc": {"provides": ["libm.so.6()(64bit)"]}})
    published = index({
        "desktop-shell": {"requires": ["libavutil-free", "libcanberra.so.0()(64bit)"]},
        "libavutil-free": {"requires": ["libm.so.6(GLIBC_2.44)(64bit)"]},
    })
    report = chk.check(CATALOG, target, published, ["tiny"])
    detail = report["tiny"]["unresolved"]
    assert detail["libm.so.6(GLIBC_2.44)(64bit)"]["class"] == "abi_symbol"
    assert detail["libcanberra.so.0()(64bit)"]["class"] == "absent"
    assert report["tiny"]["leaks"] == ["libm.so.6(GLIBC_2.44)(64bit)"]
    # The thing to do about it, named per package, not per capability.
    assert chk.rebuild_list(report) == {
        "libavutil-free": ["libm.so.6(GLIBC_2.44)(64bit)"]}


def test_an_abi_break_the_target_itself_carries_is_not_ours_to_rebuild():
    """`needer_from: target` is the base OS's own skew -- reporting it is
    right, putting it on this factory's rebuild list is not."""
    target = index({
        "glibc": {"provides": ["libm.so.6()(64bit)"]},
        "base-tool": {"requires": ["libm.so.6(GLIBC_2.44)(64bit)"]},
    })
    published = index({"desktop-shell": {"requires": ["base-tool"]}})
    report = chk.check(CATALOG, target, published, ["tiny"])
    assert report["tiny"]["unresolved"]["libm.so.6(GLIBC_2.44)(64bit)"]["class"] == "abi_symbol"
    assert report["tiny"]["leaks"] == []
    assert chk.rebuild_list(report) == {}


def _report(unresolved: list[str], *, absent: list[str] = (), resolvable=False):
    return {"tiny": {
        "roots": 1, "roots_absent": list(absent), "closure_packages": 1,
        "unresolved": {cap: {"needed_by": ["desktop-shell"],
                             "needer_from": ["published"], "class": "absent"}
                       for cap in unresolved},
        "leaks": [], "resolvable": resolvable,
    }}


def test_a_wave_that_adds_a_blocker_regresses_even_when_it_fixes_another():
    """Counts are not the contract: one fixed, one broken keeps the count."""
    baseline = chk.baseline_of(_report(["libcanberra.so.0()(64bit)"]))
    verdict = chk.compare(baseline, _report(["libvorbis.so.0()(64bit)"]))
    assert chk.regressed(verdict)
    assert verdict["tiny"]["regressions"] == ["libvorbis.so.0()(64bit)"]
    assert verdict["tiny"]["fixed"] == ["libcanberra.so.0()(64bit)"]


def test_a_wave_that_only_fixes_blockers_publishes():
    baseline = chk.baseline_of(_report(["libcanberra.so.0()(64bit)",
                                        "libvorbis.so.0()(64bit)"]))
    verdict = chk.compare(baseline, _report(["libvorbis.so.0()(64bit)"]))
    assert not chk.regressed(verdict)
    assert verdict["tiny"]["fixed"] == ["libcanberra.so.0()(64bit)"]


def test_a_root_that_stops_being_served_is_a_regression_too():
    """A wave can also break a desktop by dropping a root name from the
    prefix -- the #519 shape, where the sync lost names rather than caps."""
    baseline = chk.baseline_of(_report([]))
    verdict = chk.compare(baseline, _report([], absent=["gnome-shell"]))
    assert chk.regressed(verdict)
    assert verdict["tiny"]["regressions"] == ["gnome-shell"]


def test_a_desktop_that_was_green_and_is_not_fails_even_with_a_smaller_set():
    baseline = chk.baseline_of(_report([], resolvable=True))
    verdict = chk.compare(baseline, _report([], absent=["gnome-shell"]))
    assert verdict["tiny"]["lost_resolvable"]
    assert chk.regressed(verdict)


def test_a_desktop_the_baseline_never_measured_is_recorded_not_gated():
    verdict = chk.compare({}, _report(["libcanberra.so.0()(64bit)"]))
    assert verdict["tiny"]["new"]
    assert not chk.regressed(verdict)


def test_writing_one_architectures_baseline_leaves_the_other_alone(tmp_path):
    path = tmp_path / "baseline.json"
    measurement = {"measured_at": "2026-10-24T00:00:00+00:00",
                   "target_index": {"baseurl": "t"}, "published_index": {"baseurl": "p"},
                   "consumed_indexes": []}
    chk.write_baseline(path, "x86_64", measurement, _report(["a"]))
    chk.write_baseline(path, "aarch64", measurement, _report(["b"]))
    recorded = json.loads(path.read_text())
    assert sorted(recorded["arches"]) == ["aarch64", "x86_64"]
    assert recorded["arches"]["x86_64"]["desktops"]["tiny"]["unresolved"] == ["a"]
    assert recorded["arches"]["aarch64"]["desktops"]["tiny"]["unresolved"] == ["b"]
    # Provenance travels with the numbers: a baseline nobody can re-derive is
    # a number, not a measurement.
    assert recorded["arches"]["x86_64"]["published_index"] == {"baseurl": "p"}


def test_the_committed_baseline_covers_every_architecture_the_target_publishes():
    factory = yaml.safe_load((ROOT / "manifests" / "package-factory.yaml").read_text())
    arches = set(factory["targets"]["hummingbird"]["published_index"])
    recorded = json.loads(BASELINE.read_text())
    assert set(recorded["arches"]) == arches, (
        "the publish gate refuses an architecture it has no baseline for; a "
        "published arch without one can never publish")
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    desktops = {d for d in catalog["desktops"] if d != "bluefin"}
    for arch, recording in recorded["arches"].items():
        # --write-baseline always records the `retained` set beside the
        # desktops (check-hummingbird-installability.py RETAINED_SET).
        assert set(recording["desktops"]) - {"retained"} == desktops, arch
        assert recording["published_index"]["primary_sha256"], arch


def _repodata(tmp_path: pathlib.Path, primary: bytes) -> pathlib.Path:
    """The smallest tree gap_engine.primary_of() will read off local disk."""
    repo = tmp_path / "repo"
    (repo / "repodata").mkdir(parents=True)
    (repo / "repodata" / "primary.xml.gz").write_bytes(gzip.compress(primary))
    (repo / "repodata" / "repomd.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<repomd xmlns="http://linux.duke.edu/metadata/repo">'
        "<revision>1</revision>"
        '<data type="primary">'
        '<checksum type="sha256">unverified</checksum>'
        '<location href="repodata/primary.xml.gz"/>'
        "</data></repomd>\n")
    return repo


PRIMARY = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
           b'<metadata xmlns="http://linux.duke.edu/metadata/common" '
           b'xmlns:rpm="http://linux.duke.edu/metadata/rpm" packages="1">'
           b'<package type="rpm"><name>%s</name><arch>x86_64</arch>'
           b'<version epoch="0" ver="1" rel="1"/>'
           b"<format></format></package></metadata>\n")


def test_the_gate_reads_the_tree_on_disk_and_never_a_cached_copy_of_it(tmp_path):
    """publish-rpm-wave.sh indexes `repo/` and the gate reads it in the same
    run: a cache keyed by URL would answer with the pre-wave index."""
    repo = _repodata(tmp_path, PRIMARY % b"before")
    url = f"file://{repo}"
    cache = tmp_path / "cache"
    first = gap.parse_primary(gap.primary_of(url, cache)[0])
    assert set(first["packages"]) == {"before"}
    (repo / "repodata" / "primary.xml.gz").write_bytes(
        gzip.compress(PRIMARY % b"after"))
    second = gap.parse_primary(gap.primary_of(url, cache)[0])
    assert set(second["packages"]) == {"after"}
    assert not cache.exists(), "a local tree must not be cached at all"


def _publish_job() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["publish"]


def test_the_publish_job_asks_before_it_syncs_and_only_for_hummingbird():
    steps = _publish_job()["steps"]
    names = [step.get("name", "") for step in steps]
    gate = names.index("Refuse a wave that regresses installability")
    assert names.index("Sign and index") < gate < names.index("Push the repo to GHCR"), (
        "the tree must already be indexed, and the answer must still be able "
        "to stop the push")
    assert gate < names.index("Publish the family index as an OCI image")
    step = steps[gate]
    assert step["if"] == "${{ matrix.target == 'hummingbird' }}", (
        "every other family has its own target repository and no baseline here")
    run = step["run"]
    assert "check-hummingbird-installability.py" in run
    assert "--fail-on-regression" in run, "a report that cannot fail is not a gate"
    assert 'file://${PWD}/repo' in run, (
        "the wave's own freshly indexed tree, not the index still served")
    assert '--arch "${MATRIX_ARCHITECTURE}"' in run
    assert step["env"]["MATRIX_ARCHITECTURE"] == "${{ matrix.architecture }}"


lister = _load("list_served_nvrs", "list-served-nvrs.py")

SERVED = """<?xml version="1.0" encoding="UTF-8"?>
<metadata xmlns="http://linux.duke.edu/metadata/common"
          xmlns:rpm="http://linux.duke.edu/metadata/rpm" packages="4">
<package type="rpm"><name>ffmpeg-free</name>
<version epoch="0" ver="8.1.2" rel="12.1.bfin1"/>
<format><rpm:sourcerpm>ffmpeg-8.1.2-12.1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
<package type="rpm"><name>libavutil-free</name>
<version epoch="0" ver="8.1.2" rel="12.1.bfin1"/>
<format><rpm:sourcerpm>ffmpeg-8.1.2-12.1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
<package type="rpm"><name>zvbi</name>
<version epoch="0" ver="0.2.45" rel="1.1.bfin1"/>
<format><rpm:sourcerpm>zvbi-0.2.45-1.1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
<package type="rpm"><name>gtk4</name>
<version epoch="0" ver="4.22.1" rel="1.bfin1"/>
<format><rpm:sourcerpm>gtk4-4.22.1-1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
</metadata>
"""


def test_withholding_a_leaked_binary_withholds_its_whole_source_build():
    """`rpmspec -q` keys the chain's skip on the spec's FIRST binary, so
    withholding `libavutil-free` alone leaves `ffmpeg-free` served, ffmpeg
    skipped, and the leak exactly where it was."""
    assert lister.nvrs(SERVED, {"libavutil-free"}) == [
        "zvbi-0.2.45-1.1.bfin1", "gtk4-4.22.1-1.bfin1"]


def test_everything_else_the_index_serves_still_counts_as_built():
    """The skip is what keeps a leg incremental (#544); withholding more
    than the leak would send the chain back to tier 0."""
    assert lister.nvrs(SERVED, set()) == [
        "ffmpeg-free-8.1.2-12.1.bfin1", "libavutil-free-8.1.2-12.1.bfin1",
        "zvbi-0.2.45-1.1.bfin1", "gtk4-4.22.1-1.bfin1"]
    assert lister.nvrs(SERVED, {"zvbi"}) == [
        "ffmpeg-free-8.1.2-12.1.bfin1", "libavutil-free-8.1.2-12.1.bfin1",
        "gtk4-4.22.1-1.bfin1"]


def test_a_name_no_longer_leaking_comes_back_into_the_skip_list():
    """The list is measured per run, not committed: once the rebuild lands,
    nothing withholds it and the chain stops rebuilding it every leg."""
    assert "gtk4-4.22.1-1.bfin1" in lister.nvrs(SERVED, {"libavutil-free"})


LIBOPING = """<metadata>
<package type="rpm"><name>liboping</name>
<version epoch="0" ver="1.10.0" rel="38.1.bfin1"/>
<format><rpm:sourcerpm>liboping-1.10.0-38.1.bfin1.src.rpm</rpm:sourcerpm>
<rpm:provides><rpm:entry name="liboping.so.0()(64bit)"/></rpm:provides>
<rpm:requires><rpm:entry name="libperl.so.5.42()(64bit)"/></rpm:requires></format>
</package>
<package type="rpm"><name>liboping-devel</name>
<version epoch="0" ver="1.10.0" rel="38.1.bfin1"/>
<format><rpm:sourcerpm>liboping-1.10.0-38.1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
<package type="rpm"><name>perl-compat</name>
<version epoch="0" ver="5.42.2" rel="1.bfin1"/>
<format><rpm:sourcerpm>perl-compat-5.42.2-1.bfin1.src.rpm</rpm:sourcerpm>
<rpm:provides><rpm:entry name="libperl.so.5.42()(64bit)"/></rpm:provides></format>
</package>
</metadata>
"""


def test_a_build_that_needs_a_retired_soname_does_not_count_as_built():
    """The base still indexes an old perl-libs with libperl.so.5.42, so the
    checker finds the soname and never names liboping (#1514)."""
    assert lister.nvrs(LIBOPING, set(), {"libperl.so.5.42"}) == [
        "perl-compat-5.42.2-1.bfin1"], "requiring it counts, providing it does not"


def test_a_build_rebuilt_against_the_new_soname_counts_as_built():
    rebuilt = LIBOPING.replace("libperl.so.5.42", "libperl.so.5.44")
    assert "liboping-1.10.0-38.1.bfin1" in lister.nvrs(
        rebuilt, set(), {"libperl.so.5.42"})


def test_the_retired_soname_option_reaches_the_list(monkeypatch, capsys):
    monkeypatch.setattr(
        lister, "fetch", lambda url: b'href="repodata/x-primary.xml"'
        if url.endswith("repomd.xml") else LIBOPING.encode())
    lister.main(["https://example.test/", "--except-requires", "libperl.so.5.42"])
    assert capsys.readouterr().out == "perl-compat-5.42.2-1.bfin1\n"


def test_an_old_soname_build_does_not_withhold_the_rebuild():
    """The same for a soname: the superseded xorg-x11-server that needs
    libcrypto.so.4 stays indexed beside its rebuild (#1252). The build that
    needs it is withheld whole; the rebuild of the same names is not."""
    def build(release: str, soname: str) -> str:
        return "".join(
            f'''<package type="rpm"><name>{name}</name>
<version epoch="0" ver="21.1.26" rel="{release}"/>
<format><rpm:sourcerpm>xorg-x11-server-21.1.26-{release}.src.rpm</rpm:sourcerpm>
<rpm:requires><rpm:entry name="{needs}"/></rpm:requires></format>
</package>''' for name, needs in (
                ("xorg-x11-server-Xorg", f"{soname}()(64bit)"),
                ("xorg-x11-server-common", "pixman")))

    index = build("1.1.bfin1", "libcrypto.so.4") + build("2.1.bfin1", "libcrypto.so.3")
    assert lister.nvrs(index, set(), {"libcrypto.so.4"}) == [
        "xorg-x11-server-Xorg-21.1.26-2.1.bfin1",
        "xorg-x11-server-common-21.1.26-2.1.bfin1"]


def glibc_index(*requires: str) -> str:
    """A two-binary zvbi build whose main package needs `requires`, beside the
    glibc that provides GLIBC_2.45."""
    entries = "".join(f'<rpm:entry name="{name}"/>' for name in requires)
    return f"""<metadata>
<package type="rpm"><name>zvbi-devel</name>
<version epoch="0" ver="0.2.44" rel="4.1.bfin1"/>
<format><rpm:sourcerpm>zvbi-0.2.44-4.1.bfin1.src.rpm</rpm:sourcerpm></format>
</package>
<package type="rpm"><name>zvbi</name>
<version epoch="0" ver="0.2.44" rel="4.1.bfin1"/>
<format><rpm:sourcerpm>zvbi-0.2.44-4.1.bfin1.src.rpm</rpm:sourcerpm>
<rpm:requires>{entries}</rpm:requires></format>
</package>
<package type="rpm"><name>glibc</name>
<version epoch="0" ver="2.44.9000" rel="12.bfin1"/>
<format><rpm:sourcerpm>glibc-2.44.9000-12.bfin1.src.rpm</rpm:sourcerpm>
<rpm:provides><rpm:entry name="libc.so.6(GLIBC_2.45)(64bit)"/></rpm:provides></format>
</package>
</metadata>
"""


GLIBC = "glibc-2.44.9000-12.bfin1"
ZVBI = ["zvbi-devel-0.2.44-4.1.bfin1", "zvbi-0.2.44-4.1.bfin1"]


@pytest.mark.parametrize("requires,served", [
    (["libc.so.6(GLIBC_2.45)(64bit)"], [GLIBC]),
    (["libc.so.6(GLIBC_2.17)(64bit)", "libm.so.6(GLIBC_2.44)(64bit)"], [GLIBC]),
    (["libc.so.6(GLIBC_2.43)(64bit)"], [*ZVBI, GLIBC]),
    # 2.5 is older than 2.43: the parts are numbers, not a decimal fraction.
    (["libc.so.6(GLIBC_2.5)(64bit)", "libc.so.6(GLIBC_2.2.5)(64bit)"],
     [*ZVBI, GLIBC]),
    (["libc.so.6(GLIBC_PRIVATE)(64bit)", "libc.so.6(GLIBC_ABI_DT_RELR)(64bit)",
      "libstdc++.so.6(GLIBCXX_3.4.35)(64bit)"], [*ZVBI, GLIBC]),
], ids=["2.45", "2.44-beside-2.17", "2.43", "2.5", "non-numeric"])
def test_a_build_that_needs_a_newer_glibc_does_not_count_as_built(
        monkeypatch, capsys, requires, served):
    """Our own served glibc provides GLIBC_2.45, so the checker names none of
    these (#1252). The 2.43 row is also the state after the rebuild: the same
    NVR counts as built again."""
    monkeypatch.setattr(
        lister, "fetch", lambda url: b'href="repodata/x-primary.xml"'
        if url.endswith("repomd.xml") else glibc_index(*requires).encode())
    lister.main(["https://example.test/", "--except-glibc-newer-than", "2.43"])
    assert capsys.readouterr().out.splitlines() == served


def test_an_old_leaked_build_does_not_withhold_the_rebuild():
    """The index keeps superseded builds: zvbi 0.2.45-1.1.fc43 is still served
    beside 0.2.46. Withholding by name would rebuild zvbi in every wave."""
    leaked = glibc_index("libc.so.6(GLIBC_2.45)(64bit)")
    rebuilt = glibc_index("libc.so.6(GLIBC_2.43)(64bit)").replace(
        "4.1.bfin1", "5.1.bfin1")
    assert lister.nvrs(leaked + rebuilt, set(), glibc_limit=(2, 43)) == [
        GLIBC, "zvbi-devel-0.2.44-5.1.bfin1", "zvbi-0.2.44-5.1.bfin1"]


def test_a_malformed_glibc_version_is_refused(capsys):
    """Read as "no limit", a typo would skip every leaked package."""
    with pytest.raises(SystemExit):
        lister.main(["https://example.test/", "--except-glibc-newer-than", "2.x"])
    assert "not a glibc version" in capsys.readouterr().err


def test_both_chain_callers_withhold_what_the_checker_names():
    for path, target_expr in (
        (WORKFLOW, '"$TARGET" == hummingbird'),
        (ROOT / ".github" / "workflows" / "chain-band.yml",
         '"${INPUTS_TARGET}" = hummingbird'),
    ):
        text = path.read_text(encoding="utf-8")
        step = [s for s in yaml.safe_load(text)["jobs"].values()
                for s in s["steps"]
                if "list-served-nvrs.py" in str(s.get("run", ""))]
        assert step, path.name
        run = step[0]["run"]
        assert target_expr in run, (
            f"{path.name}: only hummingbird has an installability baseline")
        assert "--print-rebuild-names" in run and "--except-names" in run, (
            f"{path.name}: a served package the target cannot install must "
            "not count as built, or the leak outlives every wave")
        assert "--except-requires libperl.so.5.42" in run, (
            f"{path.name}: liboping's rebuild gets the NVR already served, so "
            "without this every wave skips it (#1514)")
        assert "except+=(--except-glibc-newer-than 2.43)" in run, (
            f"{path.name}: our served glibc satisfies the builds that need "
            "GLIBC_2.44, so the checker does not name them (#1252)")
        for soname in ("libcrypto.so.4", "libssl.so.4"):
            assert f"except+=(--except-requires {soname})" in run, (
                f"{path.name}: our served openssl satisfies the builds that need "
                f"{soname}, so the checker does not name them (#1252)")
