"""The generated fan-out workflow: tiers, barriers and the repository between them.

The generator hands the repository from tier to tier as a GitHub artifact:
each tier's build runners download the previous tier's repo, and a
consolidate job folds the tier's new RPMs into the next one. The publish job
then signs it and replaces the served prefix in GHCR through repo-store.sh.

It once had a --r2-state mode that carried the repository between tiers in
the R2 bucket instead. Every package prefix is served from GHCR now and the
publishers no longer touch R2, so that mode is gone; the last tests here pin
that it stays gone.
"""

import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
GENERATOR = REPO / "scripts" / "generate-distributed-workflow.py"
MANIFEST = REPO / "build-order-hummingbird-desktops.yml"
PREFIX = "hummingbird/20251124-x86_64"


def _slice():
    order = yaml.safe_load(MANIFEST.read_text())
    return [t for t in order["tiers"] if t["name"].startswith(("bootstrap", "layer-0"))]


def run_generator(tmp_path, *extra):
    src = tmp_path / "order.yml"
    src.write_text(yaml.safe_dump({"r2_path": PREFIX, "tiers": _slice()}, sort_keys=False))
    out = tmp_path / "wf.yml"
    result = subprocess.run(
        [sys.executable, str(GENERATOR), str(src), str(out),
         "--mock-config", "hummingbird-ci",
         "--r2-path", PREFIX, "--secondary-r2-path", "",
         "--no-submodules", *extra],
        capture_output=True, text=True, cwd=REPO,
    )
    return result, out


def generate(tmp_path, *extra):
    result, out = run_generator(tmp_path, *extra)
    assert result.returncode == 0, result.stderr
    return yaml.safe_load(out.read_text())


def step_names(job):
    return [s.get("name") or s.get("uses") for s in job["steps"]]


def test_every_build_runner_gets_the_previous_tiers_repository(tmp_path):
    wf = generate(tmp_path)
    for name, job in wf["jobs"].items():
        if name.startswith("build-"):
            assert "Download previous repo" in step_names(job), f"{name} has no repository"


def test_the_barrier_between_tiers_survives(tmp_path):
    """Correctness rests on this: tier N must wait for tier N-1 to consolidate."""
    wf = generate(tmp_path)
    tiers = [t["name"] for t in _slice()]
    for previous, current in zip(tiers, tiers[1:]):
        assert wf["jobs"][f"build-{current}"]["needs"] == f"consolidate-{previous}", (
            f"build-{current} does not wait for consolidate-{previous}; its packages "
            "would build against a repository missing the tier they depend on"
        )


def test_the_matrix_covers_every_package_in_the_tier(tmp_path):
    """A silently short matrix looks exactly like a complete one."""
    wf = generate(tmp_path)
    for tier in _slice():
        matrix = wf["jobs"][f"build-{tier['name']}"]["strategy"]["matrix"]["package"]
        assert len(matrix) == len(tier["packages"]), (
            f"{tier['name']}: matrix has {len(matrix)} cells for "
            f"{len(tier['packages'])} packages"
        )


def test_a_failing_package_does_not_cancel_its_tier(tmp_path):
    wf = generate(tmp_path)
    for name, job in wf["jobs"].items():
        if name.startswith("build-"):
            assert job["strategy"]["fail-fast"] is False, (
                f"{name} is fail-fast; one package failing would cancel every "
                "other package in the tier mid-build"
            )


def test_every_build_job_imports_its_package_before_building(tmp_path):
    """A fan-out runner has no spec until it imports one.

    On the first dispatch (run 31287886482) all three bootstrap-00 jobs failed
    in under three seconds, and #273's ERR trap named it exactly:

        command     : spec="$(find_spec "$pkg_dir" "$spec_override")"
        package     : <none in scope>
    """
    wf = generate(tmp_path)
    for name, job in wf["jobs"].items():
        if not name.startswith("build-"):
            continue
        names = step_names(job)
        assert "Import this package's dist-git packaging" in names, (
            f"{name} builds without importing a spec"
        )
        assert names.index("Import this package's dist-git packaging") < names.index("Build package"), (
            f"{name} imports after building, which is no import at all"
        )


def test_the_import_takes_one_package_not_the_whole_tier(tmp_path):
    """One clone per runner. --tier here would be 108 clones x 108 runners."""
    wf = generate(tmp_path)
    step = next(s for s in wf["jobs"]["build-layer-00"]["steps"]
                if s.get("name") == "Import this package's dist-git packaging")
    assert "--package" in step["run"]
    assert "--tier" not in step["run"], (
        "the import is tier-scoped, so every runner in a 108-package tier would "
        "clone all 108 -- 11664 clones against src.fedoraproject.org for one tier"
    )


def test_in_tree_packages_are_not_imported(tmp_path):
    """src/deps/* are maintained here and have no distgit to import."""
    step = next(s for s in generate(tmp_path)["jobs"]["build-layer-00"]["steps"]
                if s.get("name") == "Import this package's dist-git packaging")
    assert 'if [ -d "$pkg_path" ]' in step["run"], (
        "no check for an in-tree package; the import would try to clone a "
        "dist-git repo that does not exist for it"
    )


def test_the_generated_workflow_never_touches_r2(tmp_path):
    text = yaml.safe_dump(generate(tmp_path))
    for needle in ("rclone", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY",
                   "R2_ENDPOINT", "CLOUDFLARE_ACCOUNT_ID", "r2:", "cloudflarestorage"):
        assert needle not in text, f"the generated workflow still mentions {needle}"


def test_the_publish_job_goes_through_repo_store(tmp_path):
    publish = generate(tmp_path)["jobs"]["publish"]
    run = next(s["run"] for s in publish["steps"] if s.get("name") == "Publish the repository")
    assert f"repo-store.sh up local-repo/ {PREFIX}" in run


def test_r2_state_is_gone(tmp_path):
    """Carrying the repository between tiers in R2 is not an option any more."""
    result, _ = run_generator(tmp_path, "--r2-state")
    assert result.returncode != 0
    assert "--r2-state" in result.stderr
