from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/seed-tideforge-source-cache.yml"
SOURCE_CACHE_ACTION = ROOT / ".github/actions/tideforge-source-cache/action.yml"
WORKFLOWS = ROOT / ".github/workflows"


def test_seed_workflow_pushes_sources_to_oras_with_narrow_permissions():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    seed = jobs["seed"]

    assert workflow["permissions"] == {"contents": "read"}
    assert seed["permissions"] == {"contents": "read", "packages": "write"}
    assert all(
        job.get("permissions", {}).get("packages") != "write"
        for name, job in jobs.items()
        if name != "seed"
    )

    steps = seed["steps"]
    install_index = next(
        index for index, step in enumerate(steps)
        if step.get("uses") == "$/.github/actions/install-oras"
    )
    login_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "Log in to GHCR"
    )
    populate_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "Populate the store for this recipe"
    )

    assert install_index < login_index < populate_index
    login = steps[login_index]
    assert "oras login ghcr.io" in login["run"]
    assert login["env"]["GITHUB_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"
    populate = steps[populate_index]
    assert populate["env"]["TIDEFORGE_ORAS_PUSH"] == "1"


def test_source_cache_is_restore_only_and_consumers_install_oras():
    action = yaml.safe_load(SOURCE_CACHE_ACTION.read_text(encoding="utf-8"))
    cache_uses = [
        step.get("uses", "")
        for step in action["runs"]["steps"]
        if step.get("uses", "").startswith("actions/cache")
    ]

    assert cache_uses == ["actions/cache/restore@v6.1.0"]

    for workflow_path in WORKFLOWS.glob("*.yml"):
        workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
        for job_name, job in workflow.get("jobs", {}).items():
            steps = job.get("steps", [])
            if any(
                step.get("uses") == "$/.github/actions/tideforge-source-cache"
                for step in steps
            ):
                assert any(
                    step.get("uses") == "$/.github/actions/install-oras"
                    for step in steps
                ), f"{workflow_path.name}:{job_name} must install ORAS"
