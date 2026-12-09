"""A hosted build leg must leave time to hand off what it built.

Run 46895998535 (hummingbird-x86_64, hosted): CHAIN_BUDGET_SECONDS stopped
dispatching at 4.5h, but the in-flight packages drained until 5h44m. The job
then hit its 360-minute cap while "Stage banked RPMs in ORAS" pushed every RPM.
Neither upload-artifact step started, so the publish job had nothing to
download, and 74 built packages were lost.

Two properties prevent that: the build step has its own timeout, below the
job's, and the artifact the publish job reads is uploaded before the slow
ORAS push.
"""

from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = pathlib.Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish-build-chain-rpms.yml"


@pytest.fixture(scope="module")
def build() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["build"]


def _minutes(expr: str, runner: str) -> int:
    hosted, runs_on = (int(x) for x in expr.replace("}", "").split("&&")[1].split("||"))
    return hosted if runner == "hosted" else runs_on


def _index(steps, pred) -> int:
    for i, step in enumerate(steps):
        if pred(step):
            return i
    raise AssertionError("step not found")


@pytest.mark.parametrize("runner", ["hosted", "runs-on"])
def test_the_build_step_stops_before_the_job_cap(build, runner):
    step = build["steps"][_index(build["steps"], lambda s: s.get("id") == "build")]
    assert "timeout-minutes" in step, "the drain can otherwise run the job to its cap"
    step_cap = _minutes(step["timeout-minutes"], runner)
    job_cap = _minutes(build["timeout-minutes"], runner)
    assert job_cap - step_cap >= 30, "the uploads need time after the build step"


def test_the_publish_artifact_is_uploaded_before_the_oras_push(build):
    steps = build["steps"]
    upload = _index(steps, lambda s: s.get("with", {}).get("name") == "publish-rpm-${{ matrix.id }}")
    partial = _index(steps, lambda s: s.get("with", {}).get("name") == "${{ matrix.id }}-partial")
    oras = _index(steps, lambda s: s.get("name") == "Stage banked RPMs in ORAS")
    assert upload < oras and partial < oras
    for i in (upload, partial, oras):
        assert "always()" in steps[i]["if"]
