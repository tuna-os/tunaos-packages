"""A repository copied from R2 to GHCR must hold exactly the same files.

The Worker serves a moved prefix only from GHCR, so a file the copy dropped or
changed breaks every client. Falsification: make verify() ignore the `changed`
list, and test_verify_rejects_a_changed_file passes the corrupted copy.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mirror", ROOT / "scripts/ghcr_repo_mirror.py")
mirror = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mirror)


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "repo"
    (root / "repodata").mkdir(parents=True)
    (root / "repodata/repomd.xml").write_bytes(b"<repomd/>")
    (root / "a-1.0-1.el10.x86_64.rpm").write_bytes(b"rpm")
    return root


def test_layer_digest_is_the_files_sha256(tree):
    assert mirror.tree_files(tree) == {
        "a-1.0-1.el10.x86_64.rpm": sha(b"rpm"),
        "repodata/repomd.xml": sha(b"<repomd/>"),
    }


def test_an_empty_tree_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        mirror.tree_files(tmp_path)


def test_a_link_out_of_the_tree_is_refused(tree, tmp_path):
    (tmp_path / "secret").write_bytes(b"x")
    (tree / "escape.db").symlink_to(tmp_path / "secret")
    with pytest.raises(SystemExit):
        mirror.tree_files(tree)


def test_a_link_inside_the_tree_is_served_as_its_bytes(tree):
    (tree / "repo.db").symlink_to(tree / "a-1.0-1.el10.x86_64.rpm")
    assert mirror.tree_files(tree)["repo.db"] == sha(b"rpm")


def remote(monkeypatch, layers_by_manifest):
    def fake_run(*args, cwd=None):
        ref = args[-1].split("@", 1)[1]
        if ref == "sha256:top":
            return json.dumps({"manifests": [{"digest": d} for d in layers_by_manifest]})
        return json.dumps({"layers": [
            {"digest": d, "annotations": {mirror.TITLE: t}} for t, d in layers_by_manifest[ref].items()
        ]})
    monkeypatch.setattr(mirror, "run", fake_run)


def test_verify_accepts_an_exact_copy_split_across_manifests(tree, monkeypatch, capsys):
    remote(monkeypatch, {
        "sha256:p0": {"repodata/repomd.xml": sha(b"<repomd/>")},
        "sha256:p1": {"a-1.0-1.el10.x86_64.rpm": sha(b"rpm")},
    })
    mirror.verify(tree, "tuna-os/tunaos-repo/x", "sha256:top")
    assert "verified 2 files" in capsys.readouterr().out


@pytest.mark.parametrize("layers", [
    {"repodata/repomd.xml": sha(b"<repomd/>")},  # missing
    {"repodata/repomd.xml": sha(b"<repomd/>"), "a-1.0-1.el10.x86_64.rpm": sha(b"rpm"), "x.rpm": sha(b"x")},  # extra
])
def test_verify_rejects_a_missing_or_extra_file(tree, monkeypatch, layers):
    remote(monkeypatch, {"sha256:p0": layers})
    with pytest.raises(SystemExit):
        mirror.verify(tree, "tuna-os/tunaos-repo/x", "sha256:top")


def test_verify_rejects_a_changed_file(tree, monkeypatch):
    remote(monkeypatch, {"sha256:p0": {
        "repodata/repomd.xml": sha(b"<repomd/>"), "a-1.0-1.el10.x86_64.rpm": sha(b"tampered")}})
    with pytest.raises(SystemExit):
        mirror.verify(tree, "tuna-os/tunaos-repo/x", "sha256:top")


def test_push_splits_parts_and_tags_one_index(tree, monkeypatch):
    calls = []

    def fake_run(*args, cwd=None):
        calls.append(args)
        return "sha256:" + str(len(calls)) + "\n" if args[1] == "resolve" else ""
    monkeypatch.setattr(mirror, "run", fake_run)
    monkeypatch.setattr(mirror, "FILES_PER_MANIFEST", 1)
    digest = mirror.push(tree, "tuna-os/tunaos-repo/x", "current")
    pushes = [c for c in calls if c[1] == "push"]
    assert [p[4] for p in pushes] == ["ghcr.io/tuna-os/tunaos-repo/x:current-part-0",
                                      "ghcr.io/tuna-os/tunaos-repo/x:current-part-1"]
    index = [c for c in calls if c[1:4] == ("manifest", "index", "create")]
    assert index and index[0][4] == "ghcr.io/tuna-os/tunaos-repo/x:current"
    assert digest == "sha256:" + str(len(calls))


def test_pull_refuses_a_folder_that_already_holds_files(tree):
    with pytest.raises(SystemExit):
        mirror.pull(tree, "tuna-os/tunaos-repo/x", "current")


def test_pull_fetches_every_part_and_verifies(tmp_path, monkeypatch):
    dest = tmp_path / "pulled"
    parts = {"sha256:p0": {"repomd.xml": b"<repomd/>"}, "sha256:p1": {"a.rpm": b"rpm"}}

    monkeypatch.setattr(mirror, "resolve_or_none", lambda repository, tag: "sha256:top")

    def fake_run(*args, cwd=None):
        ref = args[-1].split("@", 1)[1]
        if args[1] == "pull":
            for name, data in parts[ref].items():
                (Path(args[3]) / name).write_bytes(data)
            return ""
        if ref == "sha256:top":
            return json.dumps({"manifests": [{"digest": d} for d in parts]})
        return json.dumps({"layers": [
            {"digest": sha(data), "annotations": {mirror.TITLE: name}} for name, data in parts[ref].items()]})
    monkeypatch.setattr(mirror, "run", fake_run)
    assert mirror.pull(dest, "tuna-os/tunaos-repo/x", "current") == "sha256:top"
    assert (dest / "a.rpm").read_bytes() == b"rpm"


def test_route_reads_the_deployed_map(tmp_path):
    wrangler = tmp_path / "wrangler.toml"
    wrangler.write_text('[vars]\nGHCR_ROUTES = \'{"repo/el10-x86_64/": "tuna-os/tunaos-repo/repo-el10-x86_64:current"}\'\n')
    assert mirror.route("repo/el10-x86_64", wrangler) == "tuna-os/tunaos-repo/repo-el10-x86_64:current"
    assert mirror.route("repo/el10-aarch64/", wrangler) == ""


def test_the_shipped_map_parses():
    assert isinstance(mirror.route("repo/none/"), str)


def test_served_fails_when_the_origin_serves_other_bytes(monkeypatch):
    import io

    layers = {"repodata/repomd.xml": sha(b"<repomd/>"), "a.rpm": sha(b"rpm")}

    def fake_run(*args, cwd=None):
        if args[1] == "resolve":
            return "sha256:top\n"
        return json.dumps({"layers": [{"digest": d, "annotations": {mirror.TITLE: t}} for t, d in layers.items()]})
    monkeypatch.setattr(mirror, "run", fake_run)
    origin = {"https://repo.example/p/repodata/repomd.xml": b"<repomd/>", "https://repo.example/p/a.rpm": b"rpm"}
    monkeypatch.setattr(mirror.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(origin[req.full_url]))
    mirror.served("https://repo.example", "p/", "tuna-os/tunaos-repo/x", "current")
    origin["https://repo.example/p/a.rpm"] = b"stale r2 bytes"
    with pytest.raises(SystemExit):
        mirror.served("https://repo.example", "p/", "tuna-os/tunaos-repo/x", "current")


class _Done:
    def __init__(self, code, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


@pytest.mark.parametrize("err", ["Error: ghcr.io/x:current: not found", "Error: name unknown: repository"])
def test_a_never_published_prefix_is_a_first_publish(tmp_path, monkeypatch, err):
    monkeypatch.setattr(mirror.subprocess, "run", lambda *a, **k: _Done(1, err=err))
    assert mirror.pull(tmp_path / "repo", "tuna-os/tunaos-repo/x", "current") == ""
    assert not any((tmp_path / "repo").iterdir())


def test_any_other_resolve_failure_stops_the_publish(tmp_path, monkeypatch):
    monkeypatch.setattr(mirror.subprocess, "run", lambda *a, **k: _Done(1, err="Error: 503 Service Unavailable"))
    with pytest.raises(SystemExit):
        mirror.pull(tmp_path / "repo", "tuna-os/tunaos-repo/x", "current")
