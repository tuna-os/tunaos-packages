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
        if step.get("name") == "Store the sources that are missing"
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


def load_seeder(monkeypatch):
    import importlib.util

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "seed_tideforge_sources", ROOT / "scripts/seed-tideforge-sources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_is_one_job():
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert list(jobs) == ["seed"]
    assert "strategy" not in jobs["seed"]


def test_seeder_covers_every_recipe_but_the_template(monkeypatch):
    seeder = load_seeder(monkeypatch)
    wanted = seeder.wanted(ROOT / "packages")
    for path in (ROOT / "packages").glob("*/package.yaml"):
        digest = yaml.safe_load(path.read_text())["source"]["sha256"]
        assert (digest in wanted) or path.parent.name == "_template"


def test_one_bad_source_does_not_stop_the_others(monkeypatch, capsys):
    seeder = load_seeder(monkeypatch)
    monkeypatch.setattr(seeder, "wanted", lambda _: {"a": "u1", "b": "u2", "c": "u3"})
    seen = []

    def seed(sha256, url):
        seen.append(sha256)
        if sha256 == "b":
            raise RuntimeError("checksum mismatch")
        return "present"

    monkeypatch.setattr(seeder, "seed", seed)
    monkeypatch.setattr("sys.argv", ["seed"])
    assert seeder.main() == 1
    assert sorted(seen) == ["a", "b", "c"]
    assert "::error::u2: checksum mismatch" in capsys.readouterr().out


def test_push_uses_the_bare_name_from_inside_the_directory(monkeypatch, tmp_path):
    """oras refuses an absolute path, so nothing was ever stored before."""
    seeder = load_seeder(monkeypatch)
    cache = seeder.tideforge_cache
    monkeypatch.setattr(cache, "ORAS_PUSH_ENABLED", True)
    digest = cache.store(tmp_path, b"payload").name
    calls = []
    monkeypatch.setattr(cache.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)))
    assert cache.oras_push(tmp_path, digest) is True
    command, options = calls[0]
    assert command[-1] == digest
    assert options["cwd"] == tmp_path
