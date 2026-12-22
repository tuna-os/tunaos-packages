"""The Package Factory's optional AWS path, and the way back.

The long build-chain cells hit the 360-minute cap on 4-vCPU hosted runners
(#1322, #1403). The pool in .github/runs-on.yml gives build-chain.sh 8
parallel mocks instead of 2. Nothing uses it until someone asks: a dispatch
with runner=runs-on, or the repository variable PACKAGE_FACTORY_RUNNER for
the schedule.
"""
from __future__ import annotations

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
FACTORY = yaml.safe_load((WORKFLOWS / "package-factory.yml").read_text(encoding="utf-8"))
CELL = yaml.safe_load((WORKFLOWS / "package-factory-cell.yml").read_text(encoding="utf-8"))
POOL = yaml.safe_load((ROOT / ".github" / "runs-on.yml").read_text(encoding="utf-8"))
RUNS_ON = CELL["jobs"]["build"]["runs-on"]


def test_hosted_is_the_default_everywhere():
    dispatch = FACTORY[True]["workflow_dispatch"]["inputs"]["runner"]
    assert dispatch["default"] == "hosted"
    assert set(dispatch["options"]) == {"hosted", "runs-on"}
    assert CELL[True]["workflow_call"]["inputs"]["runner"]["default"] == "hosted"
    assert RUNS_ON.rstrip().endswith("|| matrix.runner }}")


def test_only_a_dispatch_or_the_schedule_variable_can_choose_the_pool():
    choice = FACTORY["jobs"]["plan"]["outputs"]["runner"]
    assert "github.event_name == 'workflow_dispatch' && inputs.runner" in choice
    assert "github.event_name == 'schedule' && vars.PACKAGE_FACTORY_RUNNER" in choice
    assert choice.rstrip().endswith("|| 'hosted' }}")


def test_a_pull_request_never_reaches_the_pool():
    assert "github.event_name != 'pull_request'" in RUNS_ON
    # The guard has to sit before the label is built, in the same && chain.
    assert RUNS_ON.index("!= 'pull_request'") < RUNS_ON.index("format(")


def test_only_build_chain_cells_move():
    assert "matrix.engine == 'build-chain'" in RUNS_ON


def test_every_shard_follows_the_same_choice():
    shards = [job for name, job in FACTORY["jobs"].items() if re.fullmatch(r"build-\d+", name)]
    assert len(shards) == 6
    for job in shards:
        assert job["with"]["runner"] == "${{ needs.plan.outputs.runner }}"


def test_the_labels_name_pools_that_exist():
    """RunsOn has no runner for an unknown name, so the job would queue forever."""
    referenced = set(re.findall(r"'(chain-[a-z0-9]+)'", RUNS_ON))
    assert referenced == {"chain-amd64", "chain-arm64"}
    assert referenced <= set(POOL["runners"])
    assert "matrix.architecture == 'aarch64' && 'chain-arm64'" in RUNS_ON


def test_the_stuck_run_recovery_works():
    """Redispatching the same cell as `hosted` must cancel a run waiting on
    AWS, so the runner choice cannot be part of the concurrency group."""
    group = FACTORY["concurrency"]["group"]
    assert "inputs.runner" not in group
    assert "inputs.cell" in group
