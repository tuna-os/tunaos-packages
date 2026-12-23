"""The closure check measures what a served index delivers, signatures on.

It must be read-only, stay out of required checks, and go red when a package
is absent, too old, or supplied by another repository.
"""
from __future__ import annotations

import configparser
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-el10-closure.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "check-el10-aarch64-closures.yml"
PANTHEON_WORKFLOW = ROOT / ".github" / "workflows" / "check-pantheon-fedora-install.yml"
PANTHEON_MANIFEST = ROOT / "build-order-pantheon-fedora.yml"
LOCK = ROOT / ".github" / "workflows" / "actions.lock"

# FAKE_SERVED is what the leg's own index carries. The real dnf aborts the whole
# transaction when one requested name has no candidate, and so does this one.
DNF = """#!/bin/sh
# Not echo: dash, which is sh on Ubuntu, would expand the \\n of a --qf.
printf '%s\\n' "$*" >>"$FAKE_LOG"
for name; do :; done
case "$*" in
  *repoquery*--installed*) printf '%b' "$FAKE_ORIGIN" ;;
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
  "-qf "*)
    # FAKE_OWNERS is a list of PATH=PACKAGE. The real rpm answers from its
    # database, even for a file that is gone from the disk.
    for owner in $FAKE_OWNERS; do
      [ "${owner%%=*}" != "$name" ] || { echo "${owner#*=}"; exit 0; }
    done
    echo "file $name is not owned by any package"
    exit 1 ;;
  *--qf*) printf %s "$FAKE_VERSION" ;;
  *) echo "$name-$FAKE_VERSION-1.el10.aarch64" ;;
esac
"""


def run(tmp_path, *, origin="tunaos-closure", version="50.1", install="0",
        query="0", packages="gnome-shell", served=None, extra="",
        minimum="gnome-shell=50", owners="", **inputs):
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
             "FAKE_INSTALL": install, "FAKE_OWNERS": owners, **inputs})


@pytest.mark.parametrize("origin", [
    "tunaos-closure", "@tunaos-closure",
    # dnf 4 ends the line itself, so an explicit \\n gives it a blank one too.
    "tunaos-closure\\n", "\\n @tunaos-closure \\n\\n"])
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


def test_the_el10_default_enables_epel_and_crb(tmp_path) -> None:
    assert run(tmp_path).returncode == 0
    assert (tmp_path / "dnf.log").read_text().splitlines()[:2] == [
        "-y install epel-release dnf-command(config-manager)",
        "config-manager --set-enabled crb"]


def test_a_stock_system_gets_no_extra_repositories(tmp_path) -> None:
    result = run(tmp_path, SYSTEM_REPOS="none")
    assert result.returncode == 0, result.stderr
    log = (tmp_path / "dnf.log").read_text()
    for word in ("epel", "config-manager", "crb"):
        assert word not in log
    assert "-y install gnome-shell" in log


def test_an_unknown_system_repos_value_stops_before_any_install(tmp_path) -> None:
    assert run(tmp_path, SYSTEM_REPOS="nome").returncode != 0
    assert not (tmp_path / "dnf.log").exists()


def test_the_origin_query_ends_its_line(tmp_path) -> None:
    # dnf 5 prints --qf literally; without this, two answers would run together.
    assert run(tmp_path).returncode == 0
    assert r"--installed --qf %{from_repo}\n" in (tmp_path / "dnf.log").read_text()


def test_the_owner_of_each_file_is_reported(tmp_path) -> None:
    session, greeter = tmp_path / "session", tmp_path / "greeter"
    session.touch()
    greeter.touch()
    result = run(tmp_path, OWNED_FILES=f"{session} {greeter}",
                 owners=f"{session}=pantheon-session-8-1 {greeter}=a-greeter-8-1")
    assert result.returncode == 0, result.stderr
    # The blank line makes it a second Markdown table.
    assert (tmp_path / "report.md").read_text().endswith(
        "\n\n| File | Owning package |\n|---|---|\n"
        f"| {session} | pantheon-session-8-1 |\n| {greeter} | a-greeter-8-1 |\n")
    assert f"{session} is owned by pantheon-session-8-1" in result.stdout


def test_an_unowned_or_missing_file_is_red_but_the_others_are_reported(tmp_path) -> None:
    unowned, missing, owned = (tmp_path / name for name in ("unowned", "missing", "owned"))
    unowned.touch()
    owned.touch()
    result = run(tmp_path, OWNED_FILES=f"{unowned} {missing} {owned}",
                 owners=f"{missing}=ghost-1-1 {owned}=pantheon-session-8-1")
    assert result.returncode != 0
    report = (tmp_path / "report.md").read_text()
    assert f"| {unowned} | not owned by any package |" in report
    assert f"| {missing} | missing |" in report
    assert f"| {owned} | pantheon-session-8-1 |" in report
    for path in (unowned, missing):
        assert f"ERROR: {path} is" in result.stderr


@pytest.mark.parametrize("bad", ["unowned", "missing"])
def test_one_bad_file_is_enough_to_be_red(tmp_path, bad) -> None:
    (tmp_path / "unowned").touch()
    assert run(tmp_path, OWNED_FILES=str(tmp_path / bad)).returncode != 0


def test_the_pantheon_workflow_is_a_manual_read_only_measurement() -> None:
    text = PANTHEON_WORKFLOW.read_text()
    document = yaml.safe_load(text)
    assert document[True] == {"workflow_dispatch": None}
    assert document["permissions"] == {"contents": "read"}
    (job,) = document["jobs"].values()
    assert "permissions" not in job
    assert job["strategy"]["fail-fast"] is False
    assert {leg["prefix"]: leg["runner"] for leg in job["strategy"]["matrix"]["include"]} == {
        "pantheon/44-x86_64": "ubuntu-24.04", "pantheon/44-aarch64": "ubuntu-24.04-arm"}
    assert job["env"]["SYSTEM_REPOS"] == "none"
    for forbidden in ("secrets.", "github.token", "continue-on-error", "EXTRA_PREFIXES",
                      "--nogpgcheck", "--no-gpgchecks", "--skip-unavailable",
                      "--skip-broken", "gpgcheck=0"):
        assert forbidden not in text
    for step in job["steps"]:
        assert "${{" not in step.get("run", "")
    install = job["steps"][-1]["run"]
    for name in ("PREFIX", "PACKAGES", "SYSTEM_REPOS", "OWNED_FILES"):
        assert re.search(rf"--env {name}\b", install)
    assert "registry.fedoraproject.org/fedora:44 " in install


def test_the_pantheon_workflow_installs_every_package_of_the_manifest() -> None:
    (job,) = yaml.safe_load(PANTHEON_WORKFLOW.read_text())["jobs"].values()
    manifest = yaml.safe_load(PANTHEON_MANIFEST.read_text())
    paths = [package["path"] for tier in manifest["tiers"] for package in tier["packages"]]
    assert sorted(job["env"]["PACKAGES"].split()) == sorted(Path(p).name for p in paths)
    # The list holds package names, so each directory must be named after its own.
    for path in paths:
        name = Path(path).name
        spec = (ROOT / path / f"{name}.spec").read_text()
        assert re.search(rf"^Name:\s+{re.escape(name)}$", spec, re.MULTILINE)


def test_the_pantheon_workflow_asks_for_the_session_and_greeter_files() -> None:
    (job,) = yaml.safe_load(PANTHEON_WORKFLOW.read_text())["jobs"].values()
    assert job["env"]["OWNED_FILES"].split() == [
        "/usr/share/wayland-sessions/pantheon-wayland.desktop",
        "/usr/share/gnome-session/sessions/pantheon-wayland.session",
        "/usr/share/xgreeters/io.elementary.greeter.desktop",
        "/usr/bin/io.elementary.greeter",
        "/usr/share/lightdm/lightdm.conf.d/40-io.elementary.greeter.conf"]


@pytest.mark.parametrize("status", ["0", "1"])
def test_the_pantheon_install_step_ends_the_log_with_the_report(tmp_path, status) -> None:
    (job,) = yaml.safe_load(PANTHEON_WORKFLOW.read_text())["jobs"].values()
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\necho "noise from dnf"\n'
                      'echo "| the report |" >"$RUNNER_TEMP/closure/report.md"\n'
                      f"exit {status}\n")
    docker.chmod(0o755)
    summary = tmp_path / "summary.md"
    result = subprocess.run(
        ["bash", "-e", "-c", job["steps"][-1]["run"]],
        capture_output=True, text=True, check=False,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path),
             "GITHUB_STEP_SUMMARY": str(summary), "PREFIX": "pantheon/44-aarch64",
             "PACKAGES": "wingpanel"})
    assert str(result.returncode) == status, result.stderr
    assert result.stdout.endswith("| the report |\n")
    written = summary.read_text()
    assert result.stdout.endswith(written)
    assert "https://repo.tunaos.org/pantheon/44-aarch64/" in written
    assert "ghcr.io/tuna-os/tunaos-repo/pantheon-44-aarch64:current" in written
    assert ("FAILED" in written) is (status == "1")


def test_the_pantheon_workflow_is_in_the_actions_lock() -> None:
    workflows = yaml.safe_load(LOCK.read_text())["workflows"]
    assert (workflows[".github/workflows/check-pantheon-fedora-install.yml"]
            == workflows[".github/workflows/check-el10-aarch64-closures.yml"])
