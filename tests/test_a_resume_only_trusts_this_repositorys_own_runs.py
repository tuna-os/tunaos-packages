"""A fork's pull-request run must not supply the RPMs the publisher signs (#1007).

The artifacts API lists every run in the repository, including `pull_request`
runs whose head is a fork. Such a run can upload any artifact name, and can
write the correct action key into it, because the key is derived from
committed inputs. Nothing after the restore rebuilds those RPMs, so the run
that produced a candidate has to be checked before it is downloaded.
"""
from __future__ import annotations

import importlib.util
import io
import pathlib
import sys
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "restore-partial-chain-output.py"
CELL = "gnome51-el10-x86_64"
KEY = "sha256:current"
OWN = {"id": 1, "repository_id": 100, "head_repository_id": 100}
FORK = {"id": 2, "repository_id": 100, "head_repository_id": 999}


@pytest.fixture
def module():
    spec = importlib.util.spec_from_file_location("restore_partial", SCRIPT)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def artifact(run: dict | None, url: str, created_at: str) -> dict:
    return {"expired": False, "created_at": created_at, "size_in_bytes": 1,
            "archive_download_url": url, "workflow_run": run}


def partial(rpm: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("action-key.txt", f"{KEY}\n")
        archive.writestr(f"artifacts/{rpm}", "rpm")
    return buffer.getvalue()


def restore(module, monkeypatch, out, listings, blobs) -> list[str]:
    """Run main() against a fake API; return the URLs it downloaded."""
    downloaded: list[str] = []

    def api_get(url, token):
        name = url.split("?name=")[1].split("&")[0]
        return {"artifacts": listings.get(name, [])}

    def download(url, token):
        downloaded.append(url)
        return blobs[url]

    monkeypatch.setattr(module, "api_get", api_get)
    monkeypatch.setattr(module, "download_artifact", download)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "restore", "--cell-id", CELL, "--action-key", KEY,
        "--out-dir", str(out), "--repository", "o/r"])
    assert module.main() == 0
    return downloaded


@pytest.mark.parametrize("name", [f"{CELL}-partial", CELL])
def test_a_forks_artifact_restores_nothing(module, monkeypatch, tmp_path, capsys, name):
    out = tmp_path / "cell"
    downloaded = restore(
        module, monkeypatch, out,
        {name: [artifact(FORK, "fork", "2026-11-14T00:00:00Z")]},
        {"fork": partial("evil-1-1.x86_64.rpm")})
    assert downloaded == [], "a fork's artifact must not even be downloaded"
    assert not out.exists()
    assert "ignoring 1" in capsys.readouterr().out


def test_newer_fork_artifacts_do_not_shadow_our_own(module, monkeypatch, tmp_path):
    """More of them than MAX_CANDIDATES, so dropping them late would fail too."""
    out = tmp_path / "cell"
    forks = [artifact(FORK, "fork", f"2026-11-14T00:00:{second:02}Z")
             for second in range(module.MAX_CANDIDATES + 1)]
    downloaded = restore(
        module, monkeypatch, out,
        {f"{CELL}-partial": [*forks, artifact(OWN, "own", "2026-11-13T00:00:00Z")]},
        {"fork": partial("evil-1-1.x86_64.rpm"), "own": partial("glib2-1-1.x86_64.rpm")})
    assert downloaded == ["own"]
    assert [p.name for p in (out / "artifacts").iterdir()] == ["glib2-1-1.x86_64.rpm"]


@pytest.mark.parametrize("run", [
    None,
    {},
    {"repository_id": 100},
    {"repository_id": 100, "head_repository_id": None},  # the fork was deleted
    {"head_repository_id": 100},
    {"repository_id": None, "head_repository_id": None},
])
def test_an_artifact_of_unknown_origin_is_refused(module, monkeypatch, run):
    listing = {"artifacts": [artifact(run, "unknown", "2026-11-14T00:00:00Z")]}
    monkeypatch.setattr(module, "api_get", lambda url, token: listing)
    assert module.unexpired_partials("o/r", CELL, "t") == []
