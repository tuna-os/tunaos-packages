"""The hummingbird fanout publisher reads and writes a prefix where the Worker
serves it.

repo.tunaos.org serves a prefix in workers/wrangler.toml's GHCR_ROUTES from
GHCR and never from R2. A publisher that still used rclone there would write
to a bucket nobody reads. Worse, it could sync down a stale R2 copy and push it
over the live one. The build-chain and Tideforge publishers follow the map in
their own steps (see
test_tideforge_publishers_follow_ghcr_routes.py). The fanout publisher goes
through .github/scripts/repo-store.sh, which asks the same map, and refuses a
prefix the map does not name rather than falling back to R2.

Falsification: point fanout-publish-one.sh's sync-up back at
`rclone sync ... r2:` and test_no_publisher_syncs_r2_directly fails; make
repo-store.sh ignore the route and test_a_routed_prefix_never_reaches_rclone
fails; give repo-store.sh an R2 fallback again and
test_an_unrouted_prefix_fails_closed fails.
"""
import importlib.util
import json
import os
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / ".github/scripts/repo-store.sh"
spec = importlib.util.spec_from_file_location("mirror", ROOT / "scripts/ghcr_repo_mirror.py")
mirror = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mirror)

PUBLISHERS = [".github/scripts/fanout-publish-one.sh"]


@pytest.mark.parametrize("path", PUBLISHERS)
def test_no_publisher_syncs_r2_directly(path):
    text = (ROOT / path).read_text()
    assert "repo-store.sh down" in text and "repo-store.sh up" in text
    assert 'r2:${R2_BUCKET}' not in text


def test_the_fanout_publisher_can_write_ghcr():
    path = ".github/workflows/build-chain-fanout.yml"
    text = (ROOT / path).read_text()
    for needed in ("packages: write", "id-token: write", "install-oras",
                   "cosign-installer", "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}"):
        assert needed in text, f"{path} lacks {needed}"


def test_converge_grants_the_fanout_publisher_its_permissions():
    text = (ROOT / ".github/workflows/converge.yml").read_text()
    waves = text.count("uses: $/.github/workflows/build-chain-fanout.yml")
    assert waves and text.count("      packages: write\n") >= waves


@pytest.mark.parametrize("pattern,rel,hit", [
    ("repodata/**", "repodata/repomd.xml", True),
    ("repodata/**", "a.rpm", False),
    ("*.db*", "tunaos.db.tar.gz", True),
    ("*.db*", "x86_64/tunaos.db", True),
    ("*.files*", "tunaos.files", True),
    ("*.db*", "tunaos-1.0-1-x86_64.pkg.tar.zst", False),
])
def test_excludes_read_like_rclone(pattern, rel, hit):
    assert mirror.excluded(rel, (pattern,)) is hit


def test_a_pulled_tree_drops_what_the_sync_down_excluded(tmp_path):
    (tmp_path / "repodata").mkdir()
    (tmp_path / "repodata/repomd.xml").write_text("x")
    (tmp_path / "a.rpm").write_text("x")
    mirror.drop_excluded(tmp_path, ("repodata/**",))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.rpm"]


def fake_bin(tmp_path):
    """rclone, oras and cosign stubs that log their arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls"
    for tool in ("rclone", "oras", "cosign"):
        script = bin_dir / tool
        script.write_text(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\nexit 1\n')
        script.chmod(0o755)
    return bin_dir, log


def store(tmp_path, *args):
    bin_dir, log = fake_bin(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "R2_BUCKET": "bluefin"}
    # R2_BUCKET is set on purpose: an R2 fallback must not come back just
    # because the variable happens to be present.
    result = subprocess.run(["bash", str(STORE), *args], env=env, cwd=ROOT,
                            capture_output=True, text=True)
    return result, (log.read_text() if log.exists() else "")


@pytest.mark.parametrize("args", [
    ("down", "unrouted/never-x86_64", "{repo}", "--exclude", "*.db*"),
    ("up", "{repo}", "unrouted/never-x86_64"),
])
def test_an_unrouted_prefix_fails_closed(tmp_path, args):
    """No route means no publish: never R2, and never exit 3, which callers
    read as "nothing published yet" and carry on from an empty tree."""
    (tmp_path / "repo").mkdir()
    result, calls = store(tmp_path, *(a.format(repo=tmp_path / "repo") for a in args))
    assert calls == "", f"an unrouted prefix reached a tool: {calls!r}"
    assert result.returncode not in (0, 3)
    assert "unrouted/never-x86_64 is not in GHCR_ROUTES" in result.stderr


def test_a_routed_prefix_never_reaches_rclone(tmp_path):
    routes = mirror.route.__defaults__[0]
    deployed = json.loads(tomllib.loads(routes.read_text())["vars"]["GHCR_ROUTES"])
    if not deployed:
        pytest.skip("no prefix is routed yet")
    prefix = next(iter(deployed)).rstrip("/")
    result, calls = store(tmp_path, "down", prefix, str(tmp_path / "repo"))
    assert "rclone" not in calls
    assert f"oras resolve ghcr.io/{deployed[prefix + '/']}" in calls
    assert result.returncode != 0  # the stub oras fails, and that stops the job


def test_a_root_file_is_its_own_key(tmp_path):
    wrangler = tmp_path / "wrangler.toml"
    wrangler.write_text("[vars]\nGHCR_ROUTES = '''{\"public.gpg\": \"tuna-os/tunaos-repo/root:current\","
                        " \"rpm/el10/aarch64/\": \"tuna-os/tunaos-repo/rpm-el10-aarch64:current\"}'''\n")
    assert mirror.route("public.gpg", wrangler) == "tuna-os/tunaos-repo/root:current"
    assert mirror.route("install.sh", wrangler) == ""
    assert mirror.route("rpm/el10/aarch64", wrangler) == "tuna-os/tunaos-repo/rpm-el10-aarch64:current"
    assert mirror.route("rpm/el10/aarch64/", wrangler) == "tuna-os/tunaos-repo/rpm-el10-aarch64:current"


def test_no_legacy_build_uploads_the_root_files_to_r2():
    # publish-repo-root-files.yml owns public.gpg and install.sh now.
    for name in ("build.yml", "build-distributed.yml"):
        text = (ROOT / ".github/workflows" / name).read_text()
        assert "r2:${R2_BUCKET}/public.gpg" not in text
        assert "repo-store.sh up" in text


def test_the_root_files_are_checked_against_what_is_served_before_a_push():
    text = (ROOT / ".github/workflows/publish-repo-root-files.yml").read_text()
    check = text.index("A file still served from R2 must match the commit")
    assert check < text.index("Push, sign and verify")
    assert "cmp -s" in text and "https://repo.tunaos.org/${name}" in text


def test_only_a_named_served_copy_may_be_replaced(tmp_path):
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/publish-repo-root-files.yml").read_text())
    step = next(s for s in wf["jobs"]["publish"]["steps"]
                if s.get("name") == "A file still served from R2 must match the commit")
    script = step["run"]
    (tmp_path / "root").mkdir()
    (tmp_path / "root/public.gpg").write_text("key")
    (tmp_path / "root/install.sh").write_text("new")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/ghcr_repo_mirror.py").write_text("print('')\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    # The stub site serves the committed key and an old install.sh.
    curl.write_text('#!/bin/sh\nfor a; do\n'
                    '  case "$prev" in --output) out=$a;; esac\n'
                    '  case "$a" in https://*) url=$a;; esac\n'
                    '  prev=$a\ndone\n'
                    'case "$url" in *public.gpg) printf key;; *) printf old;; esac > "$out"\n')
    curl.chmod(0o755)
    import hashlib
    old_sha = hashlib.sha256(b"old").hexdigest()

    def run(replace):
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "REPLACE": replace}
        return subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env,
                              capture_output=True, text=True)

    assert run("").returncode == 1
    assert run(f"install.sh={'0' * 64}").returncode == 1
    assert run(f"install.sh={old_sha}").returncode == 0
