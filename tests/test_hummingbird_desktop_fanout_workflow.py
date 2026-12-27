"""Full-chain Hummingbird cells build as the per-desktop fan-out (#821, #1409).

package-factory.yml hands them to package-factory-hummingbird-fanout.yml
(shared closure, seven owner jobs, one collector) instead of six serial
continuation shards that exceed the 6 h job limit. Canary and named-package
runs stay on the ordinary cell path.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-package-factory.py"
FACTORY = ROOT / ".github" / "workflows" / "package-factory.yml"
CELL = ROOT / ".github" / "workflows" / "package-factory-cell.yml"
FANOUT = ROOT / ".github" / "workflows" / "package-factory-hummingbird-fanout.yml"
LOCK = ROOT / ".github" / "workflows" / "actions.lock"
CELLS = {"hummingbird-x86_64", "hummingbird-aarch64"}


def plan(tmp_path: pathlib.Path, *args: str, changed: str = "") -> dict:
    command = [sys.executable, str(PLANNER), "--selector", "family=hummingbird-desktops", *args]
    if changed:
        changed_file = tmp_path / "changed.txt"
        changed_file.write_text(changed + "\n")
        command += ["--changed-files", str(changed_file)]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr[-1500:]
    return json.loads(proc.stdout)


def ids(matrix: str) -> list[str]:
    return [cell["id"] for cell in json.loads(matrix)["include"]]


def test_default_plan_keeps_the_continuation_shards(tmp_path):
    result = plan(tmp_path)
    assert result["hummingbird_fanout_count"] == 0
    assert CELLS <= set(ids(result["matrices"][0]))
    assert any(i.endswith("-c1") for i in ids(result["matrices"][1]))


def test_desktop_fanout_moves_full_chain_cells_out_of_the_shards(tmp_path):
    result = plan(tmp_path, "--desktop-fanout")
    assert {cell["id"] for cell in result["hummingbird_fanout"]} == CELLS
    assert result["hummingbird_fanout_count"] == 2
    assert all(not json.loads(matrix)["include"] for matrix in result["matrices"])
    # Still counted and inventoried, so batches, digests and the gate see them.
    assert CELLS <= {cell["id"] for cell in result["selection_inventory"]}
    assert CELLS <= {i for batch in result["planned_batches"] for i in batch["cells"]}
    assert result["count"] == 2


def test_desktop_fanout_leaves_canary_cells_on_the_cell_path(tmp_path):
    result = plan(tmp_path, "--desktop-fanout", "--canary-common", changed="scripts/tideforge.py")
    assert result["hummingbird_fanout_count"] == 0
    assert {"hummingbird-x86_64-canary", "hummingbird-aarch64-canary"} <= set(
        ids(result["matrices"][0])
    )


def test_desktop_fanout_output_is_a_matrix_with_a_count(tmp_path):
    output = tmp_path / "github-output"
    plan(tmp_path, "--desktop-fanout", "--github-output", str(output))
    lines = dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)
    assert lines["hummingbird_fanout_count"] == "2"
    assert set(ids(lines["hummingbird_fanout"])) == CELLS
    assert lines["count_0"] == "0"


def workflow(path: pathlib.Path) -> dict:
    return yaml.safe_load(path.read_text())


def test_the_factory_passes_the_flag_unless_it_is_a_single_attempt():
    text = FACTORY.read_text()
    assert re.search(r'\[ "\$SINGLE_ATTEMPT" = true \] \|\| args\+=\(--desktop-fanout\)', text)


def test_the_fanout_job_is_gated_and_grants_what_the_called_workflow_asks():
    job = workflow(FACTORY)["jobs"]["hummingbird-fanout"]
    assert "hummingbird_fanout_count" in job["if"] and "> 0" in job["if"]
    assert job["strategy"]["fail-fast"] is False
    assert "hummingbird_fanout" in job["strategy"]["matrix"]
    assert job["permissions"] == {
        "contents": "read", "actions": "write", "id-token": "write", "attestations": "write",
    }
    called = workflow(FANOUT)
    assert called[True]["workflow_call"]["inputs"]["cell"]["required"] is True
    assert called["permissions"] == {"contents": "read"}
    jobs = called["jobs"]
    assert jobs["shared"]["permissions"] == {"contents": "read", "actions": "write"}
    assert jobs["owners"]["permissions"] == {"contents": "read", "actions": "write"}
    assert jobs["collect"]["permissions"] == {
        "contents": "read", "actions": "write", "id-token": "write", "attestations": "write",
    }
    assert job["uses"].endswith("/.github/workflows/package-factory-hummingbird-fanout.yml")


def test_build_0_gates_on_count_0_so_fanout_only_runs_skip_empty_matrix():
    build_0 = workflow(FACTORY)["jobs"]["build-0"]
    assert "count_0" in build_0["if"]
    assert "needs.plan.outputs.count)" not in build_0["if"]


def test_the_gate_requires_the_fanout():
    factory = workflow(FACTORY)
    gate = factory["jobs"]["gate"]
    assert "hummingbird-fanout" in gate["needs"]
    step = next(s for s in gate["steps"] if s.get("name", "").startswith("Require every Hummingbird"))
    assert "needs.hummingbird-fanout.result" in step["env"]["FANOUT_RESULT"]
    assert "hummingbird_fanout_count" in step["env"]["FANOUT_COUNT"]
    assert '!= success' in step["run"] and "exit 1" in step["run"]


def test_the_fanout_jobs_keep_the_cell_clock_and_runner():
    cell_job = workflow(CELL)["jobs"]["build"]
    jobs = workflow(FANOUT)["jobs"]
    assert set(jobs) == {"shared", "owners", "collect"}
    expected = cell_job["runs-on"].replace("matrix.", "fromJSON(inputs.cell).")
    for name, job in jobs.items():
        assert job["timeout-minutes"] == 360 == cell_job["timeout-minutes"], name
        assert job["runs-on"] == expected, name
        assert "github.event_name != 'pull_request'" in job["runs-on"], name
    assert jobs["owners"]["strategy"]["fail-fast"] is False
    assert jobs["owners"]["strategy"]["matrix"]["owner"] == [
        "gnome", "kde", "cosmic", "niri", "xfce", "tuna", "overlay",
    ]
    assert jobs["owners"]["needs"] == "shared"
    assert jobs["collect"]["needs"] == ["shared", "owners"]
    assert "always()" in jobs["collect"]["if"]
    assert "hit != 'true'" not in jobs["collect"]["if"]


def upload_steps(job: dict) -> list[dict]:
    return [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact")]


def test_intermediates_survive_re_run_failed_jobs():
    """Re-run failed jobs starts attempt 2 for the failed jobs only.

    The shared artifact and the passing owners' intermediates stay under the
    first attempt, so no name a later job reads may carry the attempt, and a
    re-uploaded one must replace the first attempt's.
    """
    jobs = workflow(FANOUT)["jobs"]
    for name in ("shared", "owners"):
        for step in upload_steps(jobs[name]):
            with_ = step["with"]
            if with_["name"].startswith("hummingbird-fanout-logs-"):
                continue
            assert "github.run_attempt" not in with_["name"], (name, with_["name"])
            assert with_.get("overwrite") is True, (name, with_["name"])
    for name, job in jobs.items():
        if any(step.get("with", {}).get("overwrite") is True for step in upload_steps(job)):
            assert job.get("permissions", {}).get("actions") == "write", name
    reads = [
        step["with"]
        for job in jobs.values()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/download-artifact")
    ]
    assert len(reads) == 3
    for with_ in reads:
        assert "run_attempt" not in with_.get("name", "") + with_.get("pattern", ""), with_


def test_a_failed_shared_or_owner_job_keeps_its_logs():
    jobs = workflow(FANOUT)["jobs"]
    pattern = next(
        s["with"]["pattern"] for s in jobs["collect"]["steps"]
        if s.get("uses", "").startswith("actions/download-artifact")
    )
    prefix = pattern.split("*")[0]
    assert prefix == "hummingbird-fanout-${{ fromJSON(inputs.cell).id }}-"
    for name, unit in (("shared", "shared"), ("owners", "${{ matrix.owner }}")):
        logs = [
            s for s in upload_steps(jobs[name])
            if s["with"]["name"].startswith("hummingbird-fanout-logs-")
        ]
        assert len(logs) == 1, name
        step = logs[0]
        assert "failure()" in step["if"] and "cancelled()" in step["if"]
        assert "artifacts/failure-logs/" in step["with"]["path"]
        assert step["with"]["if-no-files-found"] == "ignore"
        assert f"-{unit}-" in step["with"]["name"]
        # The collector must never read a log artifact as an intermediate.
        assert not step["with"]["name"].startswith(prefix)


def test_collect_runs_on_cache_hit_and_writes_action_inputs():
    collect_steps = workflow(FANOUT)["jobs"]["collect"]["steps"]
    restore_step = next(
        s for s in collect_steps
        if s.get("uses", "").endswith("/.github/actions/tideforge-action-cache")
        and (s.get("with") or {}).get("operation") == "restore"
    )
    assert "needs.shared.outputs.hit == 'true'" in restore_step["if"]
    verify_cache = next(s for s in collect_steps if s.get("name") == "Verify restored cache")
    assert "needs.shared.outputs.hit == 'true'" in verify_cache["if"]
    for step_name in ("Record a new ActionResult", "Save validated output"):
        step = next(s for s in collect_steps if s.get("name") == step_name)
        assert "needs.shared.outputs.hit != 'true'" in step["if"]
    for step_name in (
        "Validate package installation and smoke contract",
        "Write immutable artifact checksums",
        "Generate SPDX SBOM",
        "Attest SLSA build provenance",
        "Write cell action inputs",
    ):
        step = next(s for s in collect_steps if s.get("name") == step_name)
        assert "steps.verdict.outputs.complete == 'true'" in step["if"]
        assert "hit != 'true'" not in step["if"]
    deliverable = next(
        s for s in collect_steps
        if s.get("uses", "").startswith("actions/upload-artifact")
        and (s.get("with") or {}).get("name") == "${{ fromJSON(inputs.cell).id }}"
        and "success()" in str(s.get("if", ""))
    )
    assert "action-inputs.json" in deliverable["with"]["path"]


def test_failed_merge_banks_only_verified_intermediates_via_collector():
    text = FANOUT.read_text()
    assert "cp -n" not in text
    collect_steps = workflow(FANOUT)["jobs"]["collect"]["steps"]
    bank = next(s for s in collect_steps if "Bank" in (s.get("name") or ""))
    assert "--allow-partial" in bank["run"]
    assert "--expect-parent-action-key" in bank["run"]
    assert "--expect-cell-id" in bank["run"]
    assert "--expect-architecture" in bank["run"]
    partial_upload = next(
        s for s in collect_steps
        if (s.get("with") or {}).get("name", "").endswith("-partial")
    )
    assert "needs.shared.outputs.hit != 'true'" in partial_upload["if"]
    assert "fanout-owners.json" in partial_upload["with"]["path"]


def test_partial_resume_is_isolated_by_owner():
    jobs = workflow(FANOUT)["jobs"]
    shared_steps = jobs["shared"]["steps"]
    resume_step = next(s for s in shared_steps if "Resume from a previous" in (s.get("name") or ""))
    assert ".factory/${CELL_ID}" not in resume_step["run"]
    assert "partial-resume" in resume_step["run"]
    filter_step = next(
        s for s in shared_steps
        if "collect-hummingbird-desktop-fanout.py restore-partial" in (s.get("run") or "")
    )
    assert "--owner shared" in filter_step["run"]
    owner_steps = jobs["owners"]["steps"]
    owner_filter = next(s for s in owner_steps if "restore-partial" in (s.get("run") or ""))
    assert '--owner "$OWNER"' in owner_filter["run"]
    collect_download = next(
        s for s in jobs["collect"]["steps"]
        if s.get("uses", "").startswith("actions/download-artifact")
    )
    resume_upload = next(
        s for s in shared_steps
        if s.get("uses", "").startswith("actions/upload-artifact")
        and "resume" in (s.get("with") or {}).get("name", "")
    )
    assert resume_upload["with"]["name"].startswith("hummingbird-fanout-resume-")
    assert collect_download["with"]["pattern"].startswith(
        "hummingbird-fanout-${{ fromJSON(inputs.cell).id }}-*-"
    )


def test_single_attempt_and_desktop_fanout_keeps_single_attempt_in_shard_0(tmp_path):
    head = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    proc = subprocess.run(
        [
            sys.executable, str(PLANNER),
            "--cell", "hummingbird-x86_64",
            "--single-attempt",
            "--expected-source-revision", head,
            "--desktop-fanout",
        ],
        capture_output=True, text=True, timeout=120, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["hummingbird_fanout_count"] == 0
    assert ids(result["matrices"][0]) == ["hummingbird-x86_64"]


def test_the_fanout_workflow_uses_only_locked_actions():
    locked = yaml.safe_load(LOCK.read_text())["workflows"]
    entry = locked[".github/workflows/package-factory-hummingbird-fanout.yml"]
    used = set()
    for job in workflow(FANOUT)["jobs"].values():
        for step in job["steps"]:
            action = step.get("uses", "")
            if not action or action.startswith(("$/", "./")):
                continue
            assert "@" in action, action
            used.add(action)
    local = {
        s["uses"] for job in workflow(FANOUT)["jobs"].values() for s in job["steps"]
        if s.get("uses", "").endswith("/.github/actions/tideforge-action-cache")
    }
    assert local, "the cache action is how a hit skips the fan-out"
    assert used <= set(entry), sorted(used - set(entry))
    # Any action already pinned for the cell workflow keeps the same tag.
    cell_pins = {a.split("@")[0]: a for a in locked[".github/workflows/package-factory-cell.yml"]}
    for action in entry:
        name = action.split("@")[0]
        if name in cell_pins:
            assert action == cell_pins[name]


def test_the_collector_is_the_only_writer_of_the_cell_artifacts():
    jobs = workflow(FANOUT)["jobs"]
    for name in ("shared", "owners"):
        for step in jobs[name]["steps"]:
            uploaded = step.get("with", {}).get("name", "")
            if step.get("uses", "").startswith("actions/upload-artifact"):
                assert uploaded.startswith("hummingbird-fanout-"), (name, uploaded)
    names = [
        step["with"]["name"] for step in jobs["collect"]["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact")
    ]
    assert "${{ fromJSON(inputs.cell).id }}" in names
    assert "${{ fromJSON(inputs.cell).base_id || fromJSON(inputs.cell).id }}-partial" in names
    text = FANOUT.read_text()
    assert "--expect-parent-action-key" in text
    assert text.count("--exclude-intermediate") == 1


def test_failed_cache_verification_cannot_stage_unverified_artifacts():
    jobs = workflow(FANOUT)["jobs"]
    shared_steps = jobs["shared"]["steps"]
    verdict = next(s for s in shared_steps if s.get("id") == "verdict")
    stage = next(s for s in shared_steps if s.get("id") == "stage")
    assert "steps.verdict.outcome == 'success'" in stage["if"]
    assert "steps.verdict.outputs.hit != 'true'" in stage["if"]
    assert 'rm -rf ".factory/${CELL_ID}/artifacts"' in verdict["run"]

    owner_steps = jobs["owners"]["steps"]
    owner_stage = next(s for s in owner_steps if s.get("id") == "stage")
    owner_upload = next(
        s for s in owner_steps
        if s.get("uses", "").startswith("actions/upload-artifact")
    )
    assert "steps.stage.outputs.staged == 'true'" in owner_upload["if"]
    assert "staged=true" in owner_stage["run"]
