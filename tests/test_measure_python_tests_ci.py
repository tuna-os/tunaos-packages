"""Aggregation logic of scripts/measure-python-tests-ci.py (no network)."""

import importlib.util
import json
import pathlib
from datetime import UTC, datetime

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "measure-python-tests-ci.py"
_spec = importlib.util.spec_from_file_location("measure_ci", SCRIPT)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

CUT = datetime(2026, 12, 19, 1, 0, 0, tzinfo=UTC)


def job(start, end, conclusion="success", name="Python Tests"):
    return {"name": name, "started_at": start, "completed_at": end, "conclusion": conclusion}


def test_window_split():
    runs = [
        {"id": 1, "created_at": "2026-12-12T01:00:00Z"},  # before (edge, inclusive)
        {"id": 2, "created_at": "2026-12-18T23:59:59Z"},  # before
        {"id": 3, "created_at": "2026-12-19T01:00:00Z"},  # after (cutover itself)
        {"id": 4, "created_at": "2026-12-26T01:00:00Z"},  # outside
        {"id": 5, "created_at": "2026-12-01T00:00:00Z"},  # outside
    ]
    s = m.split_runs(runs, CUT, 7)
    assert [r["id"] for r in s["before"]] == [1, 2]
    assert [r["id"] for r in s["after"]] == [3]


def test_failure_rate_excludes_cancelled_and_skipped():
    runs = [{"id": 1, "created_at": "2026-12-20T00:00:00Z", "updated_at": "2026-12-20T00:10:00Z"}]
    jobs = {
        1: [
            job("2026-12-20T00:00:00Z", "2026-12-20T00:10:00Z", "failure"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:05:00Z", "success"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:01:00Z", "cancelled"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:00:00Z", "skipped"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:30:00Z", "failure", name="Other"),
        ]
    }
    r = m.summarize(runs, jobs, "Python Tests", 7)
    assert r["jobs"] == 4
    assert r["completed"] == 2 and r["failed"] == 1
    assert r["failure_rate"] == 0.5
    assert r["cancelled"] == 1 and r["skipped"] == 1
    assert r["median_wall_min"] == 10.0
    assert r["jobs_per_run"] == 4.0


def test_peak_overlap_touching_is_not_overlap():
    jobs = [
        job("2026-12-20T00:00:00Z", "2026-12-20T00:10:00Z"),
        job("2026-12-20T00:10:00Z", "2026-12-20T00:20:00Z"),
        job("2026-12-20T00:05:00Z", "2026-12-20T00:12:00Z"),
        {"name": "x", "started_at": None, "completed_at": None},
    ]
    assert m.peak_concurrency(jobs) == 2
    assert m.peak_concurrency([]) == 0


def test_minutes_and_empty_window():
    runs = [{"id": 1, "created_at": "2026-12-20T00:00:00Z", "updated_at": "2026-12-20T00:04:00Z"}]
    jobs = {1: [job("2026-12-20T00:00:00Z", "2026-12-20T00:07:00Z")]}
    r = m.summarize(runs, jobs, "Python Tests", 7)
    assert r["job_minutes"] == 7.0 and r["job_minutes_per_day"] == 1.0
    assert r["p90_job_min"] == 7.0
    empty = m.summarize([], {}, "Python Tests", 7)
    assert empty["runs"] == 0 and empty["failure_rate"] == 0.0


def test_render_is_markdown(tmp_path):
    rep = {
        "job": "Python Tests",
        "workflow": "lint.yml",
        "cutover": "c",
        "days": 7,
        "before": m.summarize([], {}, "x", 7),
        "after": m.summarize([], {}, "x", 7),
    }
    out = m.render(rep)
    assert "| Metric | Before | After |" in out
    f = tmp_path / "r.json"
    f.write_text(json.dumps(rep))
    assert json.loads(f.read_text())["days"] == 7
