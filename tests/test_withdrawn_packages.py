"""Unit tests for scripts/withdrawn_packages.py.

Verifies manifest loading, the exact-(name, evr) matching rule, and the
createrepo_c exclude globs it computes for scripts/plan-withdrawn-excludes.py
and scripts/check-upstream-shadowing.py.
"""
from __future__ import annotations

import importlib.util
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "withdrawn_packages", ROOT / "scripts" / "withdrawn_packages.py")
assert SPEC and SPEC.loader
wp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wp)


def test_load_reads_the_real_manifest() -> None:
    """The seeded manifest (#525) is schema 1 and parses to a dict of lists."""
    targets = wp.load()
    assert "hummingbird" in targets
    assert all(isinstance(e, dict) and {"name", "evr"} <= e.keys()
               for e in targets["hummingbird"])


def test_the_real_manifest_declares_only_real_targets() -> None:
    """A typo'd target key (e.g. "hummingbrid") would load without error
    and silently withdraw nothing anywhere -- the check would go quiet for
    the wrong reason."""
    factory = yaml.safe_load(
        (ROOT / "manifests" / "package-factory.yaml").read_text(encoding="utf-8"))
    declared = set(factory.get("targets") or {})
    for target in wp.load():
        assert target in declared, (
            f"manifests/withdrawn-packages.yaml declares {target!r}, which "
            "is not a target in manifests/package-factory.yaml"
        )


def test_the_real_manifest_has_no_duplicate_entries() -> None:
    """Two entries for the same (target, name, evr) is a copy-paste slip --
    harmless to createrepo_c (the glob just matches twice) but a sign the
    manifest was edited by hand without checking what was already there."""
    for target, entries in wp.load().items():
        seen = set()
        for entry in entries:
            key = (entry.get("name"), entry.get("evr"))
            assert key not in seen, f"{target}: duplicate entry for {key}"
            seen.add(key)


def test_the_real_manifest_entries_are_glob_safe() -> None:
    """excludes_for() wraps name-evr in a glob with no escaping; a name or
    evr containing *, ?, [ or ] would make the pattern match something
    other than what the entry says, or fail to match anything at all."""
    for target, entries in wp.load().items():
        for entry in entries:
            for field in ("name", "evr"):
                value = str(entry.get(field, ""))
                assert not set(value) & set("*?[]"), (
                    f"{target}: {field}={value!r} contains a glob "
                    "metacharacter"
                )


def test_the_perl_542_xml_parser_is_withdrawn_from_hummingbird() -> None:
    """Served perl-XML-Parser-2.59-4.1.fc43 needs libperl.so.5.42, but the
    Hummingbird base moved to perl 5.44 and ships its own 2.61 (#1288). -tests
    requires that exact parser build, so the pair goes together."""
    targets = wp.load()
    for name in ("perl-XML-Parser", "perl-XML-Parser-tests"):
        assert wp.is_withdrawn(targets, "hummingbird", name, "2.59-4.1.fc43"), name


def test_the_perl_542_builds_are_withdrawn_from_hummingbird() -> None:
    """One served build per case of #1514: the base ships it for perl 5.44,
    the base does not ship it, only MODULE_COMPAT pins it, the build has an
    epoch, and a pure-perl build that only resolved through a withdrawn one."""
    targets = wp.load()
    for name, evr in (("perl-HTML-Parser", "3.85-3.1.fc43"),
                      ("perl-XML-LibXSLT", "2.003.000-8.1.fc43"),
                      ("perl-Params-Validate", "1.31-15.1.fc43"),
                      ("perl-version", "9:0.99.34-528.1.fc43"),
                      ("perl-Archive-Tar", "3.12-529.1.fc43")):
        assert wp.is_withdrawn(targets, "hummingbird", name, evr), name


def test_the_rawhide_abi_leaks_are_withdrawn_from_hummingbird() -> None:
    """Our Rawhide glibc, openssl and qt6-qtbase builds leaked into the
    Hummingbird ABI; Hummingbird ships its own (#1252, #1558)."""
    targets = wp.load()
    for name, evr in (("openssl-libs", "1:4.0.4-1.1.bfin1"),
                      ("glibc", "2.44.9000-12.bfin1"),
                      ("glibc-langpack-de", "2.44.9000-12.bfin1"),
                      ("qt6-qtbase-gui", "6.12.1-1.1.bfin1")):
        assert wp.is_withdrawn(targets, "hummingbird", name, evr), name


def test_liboping_is_rebuilt_not_withdrawn() -> None:
    """Its rebuild gets the served EVR again (Fedora's Release has not
    moved), so an entry here would hide the good build as well (#1514)."""
    assert "liboping" not in {e["name"] for e in wp.load()["hummingbird"]}


def test_load_a_missing_file_is_nothing_withdrawn(tmp_path) -> None:
    assert wp.load(tmp_path / "does-not-exist.yaml") == {}


def test_load_rejects_an_unknown_schema(tmp_path) -> None:
    """A future-schema manifest must not be silently misread as empty-safe
    or, worse, matched against the wrong field names."""
    path = tmp_path / "withdrawn.yaml"
    path.write_text("schema: 2\ntargets: {hummingbird: [{name: sudo, evr: '1'}]}\n")
    assert wp.load(path) == {}


def test_is_withdrawn_matches_name_and_evr_exactly() -> None:
    targets = {
        "hummingbird": [
            {"name": "sudo", "evr": "1.9.17-1.p2.fc43", "reason": "..."},
        ],
    }
    assert wp.is_withdrawn(targets, "hummingbird", "sudo", "1.9.17-1.p2.fc43")
    # A different target's withdrawal must not leak into this one.
    assert not wp.is_withdrawn(targets, "gnome50", "sudo", "1.9.17-1.p2.fc43")
    # A different package under the same name must not match.
    assert not wp.is_withdrawn(targets, "hummingbird", "sudo-other", "1.9.17-1.p2.fc43")


def test_is_withdrawn_does_not_match_a_different_evr() -> None:
    """A future rebuild at a new evr -- upstream dropping the package, or us
    legitimately catching back up -- must serve normally, not inherit an old
    entry's withdrawal by bare package name."""
    targets = {"hummingbird": [{"name": "sudo", "evr": "1.9.17-1.p2.fc43"}]}
    assert not wp.is_withdrawn(targets, "hummingbird", "sudo", "1.9.17-2.p2.fc43")


def test_excludes_for_builds_one_glob_per_entry() -> None:
    targets = {
        "hummingbird": [
            {"name": "sudo", "evr": "1.9.17-1.p2.fc43"},
            {"name": "bubblewrap", "evr": "0.11.2-2.1.fc43"},
        ],
        "other-target": [{"name": "unrelated", "evr": "1-1"}],
    }
    globs = wp.excludes_for(targets, "hummingbird")
    assert globs == sorted([
        "*sudo-1.9.17-1.p2.fc43.*.rpm",
        "*bubblewrap-0.11.2-2.1.fc43.*.rpm",
    ])
    # Only the requested target's entries -- a shared file must not leak
    # one target's withdrawal into another target's publish.
    assert "*unrelated-1-1.*.rpm" not in globs


def test_is_withdrawn_reads_epoch_zero_as_no_epoch() -> None:
    """check-upstream-shadowing.py reports every epoch, 0 included."""
    targets = {"hummingbird": [{"name": "sudo", "evr": "1.9.17-1.p2.fc43"},
                               {"name": "perl-version", "evr": "9:0.99-1"}]}
    assert wp.is_withdrawn(targets, "hummingbird", "sudo", "0:1.9.17-1.p2.fc43")
    assert not wp.is_withdrawn(targets, "hummingbird", "sudo", "1:1.9.17-1.p2.fc43")
    assert not wp.is_withdrawn(targets, "hummingbird", "perl-version", "0:0.99-1")


def test_excludes_for_drops_the_epoch() -> None:
    """The index reports 9:0.99.34-528.1.fc43, but an RPM file name carries no
    epoch: a glob with one matches nothing and the build stays served."""
    targets = {"hummingbird": [
        {"name": "perl-version", "evr": "9:0.99.34-528.1.fc43"}]}
    assert wp.excludes_for(targets, "hummingbird") == [
        "*perl-version-0.99.34-528.1.fc43.*.rpm"]


def test_excludes_for_an_undeclared_target_is_empty() -> None:
    assert wp.excludes_for({"hummingbird": [{"name": "sudo", "evr": "1"}]},
                            "gnome50") == []


@pytest.mark.parametrize("entry", [
    {"evr": "1.0-1"},                 # no name
    {"name": "sudo"},                 # no evr
    "not-a-mapping",                  # wrong shape entirely
])
def test_excludes_for_skips_malformed_entries(entry) -> None:
    assert wp.excludes_for({"hummingbird": [entry]}, "hummingbird") == []
