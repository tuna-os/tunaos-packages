"""A failed seed must stop the job, not wipe the published repo (#627).

build.yml and build-distributed.yml seed local-repo from the published prefix
and later push it back up to repo/10-stream-x86_64 and repo/10-x86_64 with
repo-store.sh, which makes the destination MATCH the source. A seed that failed
but was swallowed with `|| true` leaves a tree that, pushed up, deletes every
package that did not come down. That is the INCIDENT-repo-wipe-gnome.md
mechanism.

Two gates close it: the seed step fails when the pull fails (or the prefix has
no GHCR route), and a step before the upload refuses a tree with no RPMs or no
repodata. These tests run the real step scripts under bash, through the real
repo-store.sh, with a stub scripts/ghcr_repo_mirror.py and createrepo_c.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
GENERATOR = REPO / "scripts" / "generate-distributed-workflow.py"


def _generated_workflow(tmp_path):
    spec = importlib.util.spec_from_file_location("gen_dw_seed", GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    manifest = tmp_path / "order.yml"
    manifest.write_text(yaml.safe_dump(
        {"tiers": [{"name": "core", "packages": [{"path": "src/core/glibc"}]}]}))
    out = tmp_path / "wf.yml"
    mod.generate_workflow(str(manifest), str(out))
    return yaml.safe_load(out.read_text())


def _workflow(name, tmp_path):
    if name == "generated":
        return _generated_workflow(tmp_path)
    return yaml.safe_load((WORKFLOWS / name).read_text())


def _step(workflow, job, name):
    for step in workflow["jobs"][job]["steps"]:
        if step.get("name") == name:
            return step
    raise AssertionError(f"{job} has no step named {name!r}")


# Stands in for scripts/ghcr_repo_mirror.py: `route` names a GHCR ref unless
# STUB_ROUTED=0, and `pull` succeeds (prints a digest), finds nothing published
# (prints nothing, which repo-store.sh reports as exit 3) or fails.
STUB_MIRROR = """\
import os, sys
mode = sys.argv[1]
if mode == "route":
    if os.environ.get("STUB_ROUTED", "1") == "1":
        print("tuna-os/tunaos-repo/stub:current")
elif mode == "pull":
    pull = os.environ.get("STUB_PULL", "ok")
    if pull == "fail":
        sys.exit(1)
    if pull == "ok":
        print("sha256:" + "0" * 64)
else:
    sys.exit(f"stub mirror: unexpected {mode}")
"""


def _run(script, tmp_path, pull="ok", routed=True):
    """Run a step script as GitHub does (bash -e) with stubbed tools."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "createrepo_c").write_text(
        '#!/bin/sh\nfor d; do :; done\nmkdir -p "$d/repodata" && : > "$d/repodata/repomd.xml"\n')
    for f in bindir.iterdir():
        f.chmod(0o755)
    # Step scripts call repo-store.sh by its path in the checkout, and it
    # calls scripts/ghcr_repo_mirror.py next to it: the stub above.
    if not (tmp_path / ".github").exists():
        (tmp_path / ".github").symlink_to(REPO / ".github")
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "ghcr_repo_mirror.py").write_text(STUB_MIRROR)
    env = {
        "PATH": f"{bindir}:{os.path.dirname(sys.executable)}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "LOCAL_REPO": str(tmp_path / "local-repo"),
        "STUB_PULL": pull,
        "STUB_ROUTED": "1" if routed else "0",
    }
    return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                          cwd=tmp_path, env=env, capture_output=True, text=True)


# The seed reads through .github/scripts/repo-store.sh, which pulls the prefix
# from GHCR at the reference GHCR_ROUTES names.
SEED_STEP = "Seed local repo from the published repo"

SEEDS = [
    ("build.yml", "build"),
    ("build-distributed.yml", "seed-repo"),
    ("generated", "seed-repo"),
]

GUARDS = [
    ("build.yml", "build", "Publish the repository"),
    ("build-distributed.yml", "publish", "Publish the repository"),
    ("generated", "publish", "Publish the repository"),
]


@pytest.mark.parametrize("name,job", SEEDS)
def test_a_failed_seed_fails_the_step(name, job, tmp_path):
    script = _step(_workflow(name, tmp_path), job, SEED_STEP)["run"]
    result = _run(script, tmp_path, pull="fail")
    assert result.returncode != 0, (
        f"{name}: the seed step succeeded although the pull failed; the later "
        "push would then delete what did not come down.")


@pytest.mark.parametrize("name,job", SEEDS)
def test_an_unrouted_prefix_fails_the_seed(name, job, tmp_path):
    """No route is not "nothing published yet": it must stop the job."""
    script = _step(_workflow(name, tmp_path), job, SEED_STEP)["run"]
    result = _run(script, tmp_path, routed=False)
    assert result.returncode != 0, (
        f"{name}: the seed step succeeded for a prefix GHCR_ROUTES does not name")
    assert "not in GHCR_ROUTES" in result.stdout + result.stderr


@pytest.mark.parametrize("name,job", SEEDS)
def test_a_good_seed_passes(name, job, tmp_path):
    script = _step(_workflow(name, tmp_path), job, SEED_STEP)["run"]
    result = _run(script, tmp_path, pull="ok")
    assert result.returncode == 0, result.stderr


def test_the_generator_seeds_an_unpublished_prefix(tmp_path):
    """repo-store.sh exit 3 is "nothing published yet": nothing to delete."""
    script = _step(_generated_workflow(tmp_path), "seed-repo", SEED_STEP)["run"]
    assert _run(script, tmp_path, pull="empty").returncode == 0


def _guard(name, job, upload, tmp_path):
    steps = _workflow(name, tmp_path)["jobs"][job]["steps"]
    names = [s.get("name") for s in steps]
    assert "Refuse to publish an empty result" in names, f"{name}: no empty-repo guard"
    assert names.index("Refuse to publish an empty result") < names.index(upload), (
        f"{name}: the guard must run before the upload syncs up")
    return steps[names.index("Refuse to publish an empty result")]["run"]


@pytest.mark.parametrize("name,job,upload", GUARDS)
def test_the_guard_refuses_an_empty_tree(name, job, upload, tmp_path):
    script = _guard(name, job, upload, tmp_path)
    (tmp_path / "local-repo" / "repodata").mkdir(parents=True)
    (tmp_path / "local-repo" / "repodata" / "repomd.xml").write_text("<repomd/>")
    assert _run(script, tmp_path).returncode != 0


@pytest.mark.parametrize("name,job,upload", GUARDS)
def test_the_guard_refuses_a_tree_without_repodata(name, job, upload, tmp_path):
    script = _guard(name, job, upload, tmp_path)
    (tmp_path / "local-repo").mkdir()
    (tmp_path / "local-repo" / "a-1-1.x86_64.rpm").write_text("")
    assert _run(script, tmp_path).returncode != 0


@pytest.mark.parametrize("name,job,upload", GUARDS)
def test_the_guard_passes_a_real_tree(name, job, upload, tmp_path):
    script = _guard(name, job, upload, tmp_path)
    (tmp_path / "local-repo" / "repodata").mkdir(parents=True)
    (tmp_path / "local-repo" / "repodata" / "repomd.xml").write_text("<repomd/>")
    (tmp_path / "local-repo" / "a-1-1.x86_64.rpm").write_text("")
    result = _run(script, tmp_path)
    assert result.returncode == 0, result.stderr
