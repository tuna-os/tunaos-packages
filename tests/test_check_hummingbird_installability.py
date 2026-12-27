"""What we publish for Hummingbird must resolve on Hummingbird, and CI must say so.

scripts/check-hummingbird-installability.py is the static half of the gate
utah-packages runs inside the bootc-os image before it publishes: with only
the target's repository and our published prefix, does every desktop root
resolve?  Measured 2026-09-02 on the live x86_64 indexes, no desktop did --
GNOME had 30 unresolved capabilities, three of them libm.so.6(GLIBC_2.44)
from packages this factory built in a Rawhide root.  The chain had been
reporting those packages as built for weeks.

These tests drive the checker with synthetic indexes so its verdict logic is
pinned without the network, and hold that the scheduled workflow runs it.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_installability", ROOT / "scripts" / "check-hummingbird-installability.py"
)
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)


def index(packages: dict[str, dict]) -> dict:
    """Build a parsed-primary-shaped index from {name: {requires, provides}}."""
    out = {"packages": {}, "provides": {}, "provides_evr": {}, "files": set()}
    for name, spec in packages.items():
        out["packages"][name] = {
            "arch": "x86_64", "evr": spec.get("evr", "1-1"), "srpm": f"{name}-1-1.src.rpm",
            "requires": list(spec.get("requires", [])),
            "requires_versioned": [],
        }
        out["provides"].setdefault(name, set()).add(name)
        for cap in spec.get("provides", []):
            out["provides"].setdefault(cap, set()).add(name)
    return out


CATALOG = {"desktops": {
    "tiny": {"required_packages": ["desktop-shell"], "install_packages": ["desktop-shell", "file-manager"]},
}}


def test_a_closed_closure_is_resolvable():
    target = index({"glibc": {"provides": ["libc.so.6(GLIBC_2.43)(64bit)"]}, "glib2": {}})
    published = index({
        "desktop-shell": {"requires": ["glib2", "libc.so.6(GLIBC_2.43)(64bit)", "file-manager"]},
        "file-manager": {"requires": ["glib2"]},
    })
    report = chk.check(CATALOG, target, published, ["tiny"])
    assert report["tiny"]["resolvable"], report
    assert report["tiny"]["closure_packages"] == 4
    assert report["tiny"]["unresolved"] == {}


def test_a_rawhide_glibc_leak_is_named_and_attributed_to_the_published_side():
    """The GLIBC_2.44 shape: our package requires a symbol the target's
    glibc does not provide.  The report must say which side needs it, because
    a needer in OUR prefix means rebuild in the right root, while a needer in
    the target means the base OS itself is short a package."""
    target = index({"glibc": {"provides": ["libc.so.6(GLIBC_2.43)(64bit)"]}})
    published = index({
        "desktop-shell": {"requires": ["libm.so.6(GLIBC_2.44)(64bit)"]},
        "file-manager": {},
    })
    report = chk.check(CATALOG, target, published, ["tiny"])
    r = report["tiny"]
    assert not r["resolvable"]
    assert list(r["unresolved"]) == ["libm.so.6(GLIBC_2.44)(64bit)"]
    entry = r["unresolved"]["libm.so.6(GLIBC_2.44)(64bit)"]
    assert entry["needed_by"] == ["desktop-shell"]
    assert entry["needer_from"] == ["published"]


def test_a_retained_served_package_is_audited_outside_desktop_closures():
    """#557's pandoc-cli had left every desktop closure but remained served.

    Retained roots must still expose the ABI leak, or dropping a package from
    the generated desktop order makes its broken repository artifact invisible.
    """
    catalog = {
        "retained_packages": ["pandoc-cli"],
        "desktops": {},
    }
    target = index({"glibc": {"provides": ["libm.so.6(GLIBC_2.43)(64bit)"]}})
    published = index({
        "pandoc-cli": {"requires": ["libm.so.6(GLIBC_2.44)(64bit)"]},
    })

    report = chk.check(catalog, target, published, [chk.RETAINED_SET])

    assert report["retained"]["roots"] == 1
    assert report["retained"]["unresolved"] == {
        "libm.so.6(GLIBC_2.44)(64bit)": {
            "needed_by": ["pandoc-cli"],
            "needer_from": ["published"],
            "class": "absent",
        },
    }


def test_a_root_in_neither_repository_is_reported_not_swallowed():
    target = index({})
    published = index({"desktop-shell": {}})
    report = chk.check(CATALOG, target, published, ["tiny"])
    assert report["tiny"]["roots_absent"] == ["file-manager"]
    assert not report["tiny"]["resolvable"]


def test_the_published_prefix_wins_a_name_collision_but_the_target_still_provides():
    """Both repos ship `glib2`; the walk must not lose the target's other
    provides just because our copy of glib2 is the one indexed by name."""
    target = index({"glib2": {"evr": "2.89.3-1.hum1", "provides": ["libglib-2.0.so.0()(64bit)"]},
                    "only-in-target": {}})
    published = index({"glib2": {"evr": "2.89.3-1.bfin1"},
                       "desktop-shell": {"requires": ["libglib-2.0.so.0()(64bit)", "only-in-target"]},
                       "file-manager": {}})
    merged = chk.merge_indexes(published, target)
    assert merged["packages"]["glib2"]["evr"] == "2.89.3-1.bfin1"
    assert "libglib-2.0.so.0()(64bit)" in merged["provides"]
    report = chk.check(CATALOG, target, published, ["tiny"])
    assert report["tiny"]["resolvable"], report["tiny"]["unresolved"]


def test_the_report_renders_blockers_first():
    target = index({})
    published = index({"desktop-shell": {"requires": ["libmissing.so.1()(64bit)"]}, "file-manager": {}})
    text = chk.render(chk.check(CATALOG, target, published, ["tiny"]))
    assert "| `tiny` |" in text and "❌" in text
    assert ("`libmissing.so.1()(64bit)` needed by `desktop-shell` "
            "(published, absent)") in text


def test_the_checker_runs_on_a_schedule_and_on_the_inputs_that_move_it():
    wf = ROOT / ".github" / "workflows" / "hummingbird-installability.yml"
    doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
    on = doc.get("on", doc.get(True))
    assert "schedule" in on, "a gate that only runs by hand is not a gate"
    assert "workflow_dispatch" in on
    body = wf.read_text(encoding="utf-8")
    assert "scripts/check-hummingbird-installability.py" in body
    assert "GITHUB_STEP_SUMMARY" in body, "the report is the product; it must reach the summary"
    assert doc["permissions"] == {"contents": "read"}, "read-only; it publishes nothing"


def test_workflow_resolves_x86_64_oras_image_for_static_check():
    wf = ROOT / ".github" / "workflows" / "hummingbird-installability.yml"
    doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
    check = doc["jobs"]["check"]
    step = next(s for s in check["steps"] if "check-hummingbird-installability.py" in s.get("run", ""))
    assert step["env"]["ARCH"] == "${{ matrix.arch }}"
    assert step["env"]["OWNER"] == "${{ github.repository_owner }}"
    assert "${{" not in step["run"]
    assert "oci_repository.py resolve" in step["run"]
    assert "tunaos-packages:hummingbird-x86_64" in step["run"]
    assert "--published-index" in step["run"]


def test_main_forwards_arch_to_primary_of_for_published_index(monkeypatch, tmp_path):
    empty = {"packages": {}, "provides": {}, "provides_evr": {}, "files": set()}
    seen: list[tuple[str, str]] = []

    def fake_primary_of(url, cache, arch="x86_64"):
        seen.append((url, arch))
        return b"", {"baseurl": url, "revision": "test"}

    monkeypatch.setattr(chk.gap, "primary_of", fake_primary_of)
    monkeypatch.setattr(chk.gap, "parse_primary", lambda blob: empty)
    monkeypatch.setattr(chk.gap, "consumed_indexes", lambda m, a, c: [])
    assert chk.main([
        "--arch", "aarch64",
        "--target-index", "https://target/",
        "--published-index", "oci://ghcr.io/tuna-os/tunaos-packages@sha256:" + "a" * 64,
        "--desktop", "kde",
        "--cache", str(tmp_path / "cache"),
    ]) == 0
    assert ("oci://ghcr.io/tuna-os/tunaos-packages@sha256:" + "a" * 64, "aarch64") in seen


# --- --print-missing-sources (#1308) ---------------------------------------

BUILD_ORDER = {"tiers": [
    {"name": "layer-00", "packages": [
        {"path": "src/hummingbird/libvorbis", "distgit": "libvorbis"},
        {"path": "src/hummingbird/zz-first", "distgit": "zz-first"},
    ]},
    {"name": "layer-01", "packages": [
        {"path": "src/hummingbird/aa-second", "distgit": "aa-second"},
        {"path": "src/gnome-51/libadwaita"},
    ]},
    {"name": "local-00", "packages": [{"path": "src/xfce-wayland/xfwl4"}]},
]}


def missing_from(requires: list[str], reference: dict, roots: list[str] | None = None) -> dict:
    """The missing-source plan for one published shell with these Requires."""
    catalog = {"desktops": {"tiny": {"required_packages": ["desktop-shell", *(roots or [])]}}}
    published = index({"desktop-shell": {"requires": requires}})
    published["packages"]["desktop-shell"]["srpm"] = "shell-src-1-1.src.rpm"
    report = chk.check(catalog, index({}), published, ["tiny"])
    return chk.missing_sources(report, reference, BUILD_ORDER, published)


def reference_of(**binaries: tuple[str, list[str]]) -> dict:
    """{binary: (source, provides)} -> a parsed reference index."""
    names = {name.replace("__", "-"): spec for name, spec in binaries.items()}
    out = index({name: {"provides": provides} for name, (_, provides) in names.items()})
    for name, (source, _) in names.items():
        out["packages"][name]["srpm"] = f"{source}-1-1.src.rpm"
    return out


def test_a_missing_soname_maps_to_its_queued_source_package():
    reference = reference_of(vorbis__libs=("libvorbis", ["libvorbis.so.0()(64bit)"]))
    plan = missing_from(["libvorbis.so.0()(64bit)"], reference)
    assert plan["queued"] == ["libvorbis"]
    assert plan["not_queued"] == {} and plan["unmapped"] == {}
    assert "packages=libvorbis" in chk.render_missing_sources(plan).splitlines()


def test_a_missing_source_outside_the_build_order_names_who_needs_it():
    reference = reference_of(python3__vdirsyncer=("vdirsyncer", ["vdirsyncer"]))
    plan = missing_from(["vdirsyncer"], reference)
    assert plan["queued"] == []
    assert plan["not_queued"] == {"vdirsyncer": {"vdirsyncer": ["desktop-shell"]}}
    text = chk.render_missing_sources(plan)
    assert "- `vdirsyncer`: `vdirsyncer` needed by `desktop-shell`" in text
    assert "packages=" not in text, "an empty packages= would build the whole order"


def test_a_capability_no_reference_package_provides_is_unmapped():
    plan = missing_from(["libgone.so.1()(64bit)"], reference_of())
    assert plan["unmapped"] == {"libgone.so.1()(64bit)": ["desktop-shell"]}
    assert ("- `libgone.so.1()(64bit)` needed by `desktop-shell`"
            in chk.render_missing_sources(plan))


def test_a_root_fedora_does_not_carry_maps_through_its_local_path():
    plan = missing_from([], reference_of(), roots=["xfwl4", "nowhere"])
    assert plan["queued"] == ["xfwl4"]
    assert plan["unmapped"] == {"nowhere": ["root of tiny"]}


def test_an_arch_qualified_capability_maps_through_that_arch_reference():
    reference = reference_of(libadwaita=("libadwaita", ["libadwaita(aarch-64)"]))
    plan = missing_from(["libadwaita(aarch-64)", "libadwaita(x86-64)"], reference)
    assert plan["queued"] == ["libadwaita"], "the last path component is the name"
    assert list(plan["unmapped"]) == ["libadwaita(x86-64)"]


def test_queued_sources_come_out_once_in_build_order_sequence():
    reference = reference_of(
        a__libs=("aa-second", ["liba.so.1()(64bit)", "liba2.so.1()(64bit)"]),
        z__libs=("zz-first", ["libz.so.9()(64bit)"]))
    plan = missing_from(
        ["liba.so.1()(64bit)", "liba2.so.1()(64bit)", "libz.so.9()(64bit)"],
        reference, roots=["xfwl4"])
    assert plan["queued"] == ["zz-first", "aa-second", "xfwl4"]
    assert "packages=zz-first,aa-second,xfwl4" in chk.render_missing_sources(plan)


def test_a_published_package_with_a_wrong_abi_is_a_rebuild_not_a_missing_source():
    """The needer is rebuilt, under its SOURCE name; the soname it wants is
    not looked up, although the reference could name a provider for it."""
    catalog = {"desktops": {"tiny": {"required_packages": ["desktop-shell"]}}}
    target = index({"jsoncpp": {"provides": ["libjsoncpp.so.27()(64bit)"]}})
    published = index({"desktop-shell": {"requires": ["libjsoncpp.so.26()(64bit)"]}})
    published["packages"]["desktop-shell"]["srpm"] = "shell-src-1-1.src.rpm"
    report = chk.check(catalog, target, published, ["tiny"])
    reference = reference_of(jsoncpp=("jsoncpp", ["libjsoncpp.so.26()(64bit)"]))
    plan = chk.missing_sources(report, reference, BUILD_ORDER, published)
    assert plan["queued"] == [] and plan["not_queued"] == {} and plan["unmapped"] == {}
    assert plan["rebuild"] == {"desktop-shell": {
        "source": "shell-src", "capabilities": ["libjsoncpp.so.26()(64bit)"]}}
    assert ("- `desktop-shell` (source `shell-src`): `libjsoncpp.so.26()(64bit)`"
            in chk.render_missing_sources(plan))


def run_main(monkeypatch, tmp_path, *options: str) -> list[str]:
    """Run main() without a network and return every index URL it loaded."""
    seen: list[str] = []

    def fake_primary_of(url, cache, arch="x86_64"):
        seen.append(url)
        return url.encode(), {"baseurl": url, "revision": "test"}

    monkeypatch.setattr(chk.gap, "primary_of", fake_primary_of)
    monkeypatch.setattr(chk.gap, "parse_primary", lambda blob: index({}))
    monkeypatch.setattr(chk.gap, "consumed_indexes", lambda m, a, c: [])
    assert chk.main(["--arch", "aarch64", "--target-index", "https://target/",
                     "--published-index", "https://published/", "--desktop", "xfce",
                     "--cache", str(tmp_path / "cache"), *options]) == 0
    return seen


def test_only_the_new_option_loads_the_reference_index(monkeypatch, tmp_path, capsys):
    for options in ([], ["--json"], ["--print-rebuild-names"]):
        assert run_main(monkeypatch, tmp_path, *options) == ["https://target/", "https://published/"]
        assert "packages=" not in capsys.readouterr().out
    seen = run_main(monkeypatch, tmp_path, "--print-missing-sources")
    assert len(seen) == 3
    assert "/rawhide/Everything/aarch64/" in seen[2], "the reference must match --arch"
    assert "x86_64" not in seen[2]
    # xfwl4 is an xfce root that only the real build order's local path names.
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("packages="))
    assert "xfwl4" in line.removeprefix("packages=").split(",")


def run_gate(monkeypatch, tmp_path, was_blocked: list[str]) -> int:
    """Run the publish gate on empty indexes, so every tiny root is absent."""
    monkeypatch.setattr(chk.gap, "primary_of",
                        lambda url, cache, arch="x86_64": (b"", {"baseurl": url, "revision": "t"}))
    monkeypatch.setattr(chk.gap, "parse_primary", lambda blob: index({}))
    monkeypatch.setattr(chk.gap, "consumed_indexes", lambda m, a, c: [])
    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(yaml.safe_dump(CATALOG), encoding="utf-8")
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"arches": {"aarch64": {"desktops": {"tiny": {
        "roots_absent": was_blocked, "unresolved": [], "leaks": [],
        "resolvable": not was_blocked}}}}}), encoding="utf-8")
    return chk.main(["--arch", "aarch64", "--target-index", "https://target/",
                     "--published-index", "https://published/",
                     "--catalog", str(catalog), "--baseline", str(baseline),
                     "--cache", str(tmp_path / "cache"), "--fail-on-regression"])


def test_a_regression_names_its_blockers_in_one_annotation(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run_gate(monkeypatch, tmp_path, ["file-manager"]) == 1
    captured = capsys.readouterr()
    # stdout is piped into the summary file, so the annotation must not be there.
    assert "::error" not in captured.out
    assert [x for x in captured.err.splitlines() if x.startswith("::error")] == [
        "::error title=hummingbird-installability::New blockers on aarch64: tiny: desktop-shell"]
    assert "regresses the recorded installability baseline" in captured.err


def test_there_is_no_annotation_without_a_regression_or_outside_actions(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run_gate(monkeypatch, tmp_path, ["desktop-shell", "file-manager"]) == 0
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert run_gate(monkeypatch, tmp_path, []) == 1
    captured = capsys.readouterr()
    assert "::error" not in captured.out + captured.err


def test_the_annotation_covers_each_desktop_and_a_lost_one_without_a_new_name():
    verdict = {
        "xfce": {"new": False, "regressions": ["100%()", "b"], "fixed": [], "lost_resolvable": True},
        "kde": {"new": False, "regressions": [], "fixed": [], "lost_resolvable": True},
        "niri": {"new": False, "regressions": [], "fixed": ["c"], "lost_resolvable": False},
        "gnome": {"new": True, "regressions": [], "fixed": [], "lost_resolvable": False},
    }
    assert chk.regression_annotation(verdict, "x86_64") == (
        "::error title=hummingbird-installability::New blockers on x86_64: "
        "kde: no longer resolvable; xfce: 100%25(), b")


# --- installability_serves (#1579) -----------------------------------------

def test_the_default_run_counts_utah_for_every_desktop_whose_image_enables_it(
        monkeypatch, tmp_path, capsys):
    """Through the real manifest, loader and index metadata: no --consumed-index."""
    utah = index({"alsa-firmware": {}})

    def fake_primary_of(url, cache, arch="x86_64"):
        blob = b"utah" if "utah-packages" in url else b""
        return blob, {"baseurl": url, "revision": "test", "primary_sha256": "0" * 64}

    monkeypatch.setattr(chk.gap, "primary_of", fake_primary_of)
    monkeypatch.setattr(chk.gap, "parse_primary",
                        lambda blob: utah if blob == b"utah" else index({}))
    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(yaml.safe_dump({
        "desktops": {name: {"required_packages": ["alsa-firmware"]}
                     for name in ("gnome", "tuna", "cosmic", "kde")},
        "retained_packages": ["alsa-firmware"],
    }))

    assert chk.main(["--catalog", str(catalog), "--json",
                     "--cache", str(tmp_path / "cache")]) == 0

    report = json.loads(capsys.readouterr().out)["desktops"]
    for name in ("gnome", "tuna", "cosmic"):
        assert report[name]["resolvable"], name
    for name in ("kde", chk.RETAINED_SET):
        assert report[name]["roots_absent"] == ["alsa-firmware"], name


def test_the_installability_scope_does_not_widen_the_build_orders_view(tmp_path):
    contract = chk.factory_contract.load_contract(
        ROOT / "manifests" / "package-factory.yaml")
    utah = contract.target("hummingbird").verification.consumed_index("utah-packages")

    entry = {**utah.as_dict(), "_have": {"alsa-firmware"}, "_have_evr": {}}

    assert entry["serves"] == ["gnome"]
    for desktop in ("tuna", "cosmic", None):
        have, _ = chk.gap.desktop_available(set(), {}, [entry], desktop)
        assert have == set(), desktop
