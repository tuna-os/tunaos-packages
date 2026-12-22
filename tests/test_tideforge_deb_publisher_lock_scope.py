"""The shared publish-rpms lock (deb publisher) is held by the publish job only.

A workflow-level lock put the whole run (incl. the long build matrix) in the
group's single pending slot, so a newer publisher cancelled it (#560).
"""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "publish-tideforge-debs.yml"


@pytest.fixture(scope="module")
def wf():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def test_publish_job_holds_the_shared_lock(wf):
    assert wf["jobs"]["publish"]["concurrency"] == {
        "group": "publish-rpms",
        "cancel-in-progress": False,
        "queue": "max",
    }


def test_no_workflow_level_concurrency(wf):
    assert "concurrency" not in wf


@pytest.mark.parametrize("job", ["plan", "build", "verify"])
def test_other_jobs_do_not_hold_the_lock(wf, job):
    assert "concurrency" not in wf["jobs"][job]
