"""The closure check measures what a served index delivers, signatures on.

It must be read-only, stay out of required checks, and go red when a package
is absent, too old, or supplied by another repository.
"""
from __future__ import annotations

import configparser
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-el10-closure.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "check-el10-aarch64-closures.yml"

# FAKE_SERVED is what the leg's own index carries. The real dnf aborts the whole
# transaction when one requested name has no candidate, and so does this one.
DNF = """#!/bin/sh
echo "$*" >>"$FAKE_LOG"
for name; do :; done
case "$*" in
  *repoquery*--installed*) echo "$FAKE_ORIGIN" ;;
  *--repo=tunaos-closure*repoquery*)
    [ "$FAKE_QUERY" = 0 ] || exit "$FAKE_QUERY"
    case " $FAKE_SERVED " in *" $name "*) echo "$name" ;; esac ;;
  "-y install epel-release"*) ;;
  "-y install "*)
    shift 2
    for name; do
      case " $FAKE_SERVED " in *" $name "*) ;; *) exit 1 ;; esac
    done
    exit "$FAKE_INSTALL" ;;
esac
"""
RPM = """#!/bin/sh
for name; do :; done
case "$*" in
  *--qf*) printf %s "$FAKE_VERSION" ;;
  *) echo "$name-$FAKE_VERSION-1.el10.aarch64" ;;
esac
"""


def run(tmp_path, *, origin="tunaos-closure", version="50.1", install="0",
        query="0", packages="gnome-shell", served=None, extra="",
        minimum="gnome-shell=50"):
    for name, body in (("dnf", DNF), ("rpm", RPM)):
        tool = tmp_path / name
        tool.write_text(body)
        tool.chmod(0o755)
    return subprocess.run(
        ["bash", str(SCRIPT)], capture_output=True, text=True, check=False,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}",
             "PREFIX": "gnome50/10-stream-aarch64", "PACKAGES": packages,
             "EXTRA_PREFIXES": extra,
             "MINIMUM": minimum, "REPORT": str(tmp_path / "report.md"),
             "REPO_FILE": str(tmp_path / "closure.repo"),
             "FAKE_LOG": str(tmp_path / "dnf.log"), "FAKE_QUERY": query,
             "FAKE_SERVED": packages if served is None else served,
             "FAKE_ORIGIN": origin, "FAKE_VERSION": version,
             "FAKE_INSTALL": install})


@pytest.mark.parametrize("origin", ["tunaos-closure", "@tunaos-closure"])
def test_a_resolved_closure_passes_and_is_reported(tmp_path, origin) -> None:
    result = run(tmp_path, origin=origin)
    assert result.returncode == 0, result.stderr
    assert ("| gnome-shell-50.1-1.el10.aarch64 | tunaos-closure |"
            in (tmp_path / "report.md").read_text())
    repo = (tmp_path / "closure.repo").read_text().splitlines()
    for line in ("baseurl=http://127.0.0.1:8735/gnome50/10-stream-aarch64/",
                 "gpgcheck=1", "repo_gpgcheck=1",
                 "gpgkey=http://127.0.0.1:8735/public.gpg"):
        assert line in repo


@pytest.mark.parametrize("fake", [
    {"install": "1"}, {"query": "1"}, {"version": "49.4"}, {"origin": "epel"}, {"origin": ""}])
def test_an_unresolved_old_or_foreign_package_is_red(tmp_path, fake) -> None:
    assert run(tmp_path, **fake).returncode != 0


def test_a_dependency_index_is_configured_with_both_signature_checks(tmp_path) -> None:
    result = run(tmp_path, extra="rpm/el10/aarch64 other/aarch64")
    assert result.returncode == 0, result.stderr
    repos = configparser.ConfigParser()
    repos.read(tmp_path / "closure.repo")
    assert {name: repos[name]["baseurl"] for name in repos.sections()} == {
        "tunaos-closure": "http://127.0.0.1:8735/gnome50/10-stream-aarch64/",
        "tunaos-extra-1": "http://127.0.0.1:8735/rpm/el10/aarch64/",
        "tunaos-extra-2": "http://127.0.0.1:8735/other/aarch64/"}
    for name in repos.sections():
        assert repos[name]["gpgcheck"] == "1"
        assert repos[name]["repo_gpgcheck"] == "1"
        assert repos[name]["gpgkey"] == "http://127.0.0.1:8735/public.gpg"


def test_a_named_package_from_a_dependency_index_is_red(tmp_path) -> None:
    result = run(tmp_path, extra="rpm/el10/aarch64", origin="tunaos-extra-1")
    assert result.returncode != 0
    assert "did not come from gnome50/10-stream-aarch64" in result.stderr


def test_an_absent_name_is_red_but_the_others_are_still_measured(tmp_path) -> None:
    result = run(tmp_path, packages="xfce4-session xfwm4 gtkgreet",
                 served="xfce4-session gtkgreet", minimum="")
    assert result.returncode != 0
    assert "xfwm4 is not in gnome50/10-stream-aarch64" in result.stderr
    report = (tmp_path / "report.md").read_text()
    assert "| xfwm4 | not in the index |" in report
    for name in ("xfce4-session", "gtkgreet"):
        assert f"| {name}-50.1-1.el10.aarch64 | tunaos-closure |" in report


def test_a_failed_transaction_is_still_reported(tmp_path) -> None:
    result = run(tmp_path, packages="xfwm4 gtkgreet", served="gtkgreet",
                 install="1", minimum="")
    assert result.returncode != 0
    report = (tmp_path / "report.md").read_text()
    assert "| xfwm4 | not in the index |" in report
    assert "| gtkgreet | in the index, but the install failed |" in report


def test_an_index_with_none_of_the_names_installs_nothing(tmp_path) -> None:
    assert run(tmp_path, served="").returncode != 0
    assert "| gnome-shell | not in the index |" in (tmp_path / "report.md").read_text()


def test_the_workflow_is_a_manual_read_only_measurement() -> None:
    text = WORKFLOW.read_text()
    document = yaml.safe_load(text)
    assert document[True] == {"workflow_dispatch": None}
    assert document["permissions"] == {"contents": "read"}
    job = document["jobs"]["closure"]
    assert job["strategy"]["fail-fast"] is False
    assert {leg["leg"]: leg["prefix"] for leg in job["strategy"]["matrix"]["include"]} == {
        "gnome": "gnome50/10-stream-aarch64", "xfce": "xfce/10-stream-aarch64",
        "cosmic": "rpm/el10/aarch64", "tuna": "rpm/el10/aarch64"}
    # gtkgreet requires greetd, which only the Tideforge index serves (#482).
    assert {leg["leg"]: leg["extra"] for leg in job["strategy"]["matrix"]["include"]} == {
        "gnome": "", "xfce": "rpm/el10/aarch64", "cosmic": "", "tuna": ""}
    # #1251 names xfwm4, but the EL10 stack is Wayland-only: xfwl4 replaces it.
    packages = {leg["leg"]: leg["packages"] for leg in job["strategy"]["matrix"]["include"]}
    assert packages["xfce"].split() == [
        "xfce4-session", "xfwl4", "thunar", "xfce4-terminal", "gtkgreet"]
    assert job["env"]["EXTRA_PREFIXES"] == "${{ matrix.extra }}"
    assert "--env EXTRA_PREFIXES" in text
    for forbidden in ("secrets.", "continue-on-error"):
        assert forbidden not in text
    for forbidden in ("--nogpgcheck", "--skip-unavailable", "--skip-broken"):
        assert forbidden not in text + SCRIPT.read_text()
