"""The closure check measures what a served index delivers, signatures on.

It must be read-only, stay out of required checks, and go red when a package
is absent, too old, or supplied by another repository.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-el10-closure.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "check-el10-aarch64-closures.yml"

DNF = """#!/bin/sh
case "$*" in
  *repoquery*) echo "$FAKE_ORIGIN" ;;
  "-y install gnome-shell") exit "${FAKE_INSTALL:-0}" ;;
esac
"""
RPM = """#!/bin/sh
case "$*" in
  *--qf*) printf %s "$FAKE_VERSION" ;;
  *) echo "gnome-shell-$FAKE_VERSION-1.el10.aarch64" ;;
esac
"""


def run(tmp_path, *, origin="tunaos-closure", version="50.1", install="0"):
    for name, body in (("dnf", DNF), ("rpm", RPM)):
        tool = tmp_path / name
        tool.write_text(body)
        tool.chmod(0o755)
    return subprocess.run(
        ["bash", str(SCRIPT)], capture_output=True, text=True, check=False,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}",
             "PREFIX": "gnome50/10-stream-aarch64", "PACKAGES": "gnome-shell",
             "MINIMUM": "gnome-shell=50", "REPORT": str(tmp_path / "report.md"),
             "REPO_FILE": str(tmp_path / "closure.repo"),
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
    {"install": "1"}, {"version": "49.4"}, {"origin": "epel"}, {"origin": ""}])
def test_an_unresolved_old_or_foreign_package_is_red(tmp_path, fake) -> None:
    assert run(tmp_path, **fake).returncode != 0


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
    for forbidden in ("secrets.", "continue-on-error"):
        assert forbidden not in text
    for forbidden in ("--nogpgcheck", "--skip-unavailable", "--skip-broken"):
        assert forbidden not in text + SCRIPT.read_text()
