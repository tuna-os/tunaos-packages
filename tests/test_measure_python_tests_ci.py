"""Aggregation logic of scripts/measure-python-tests-ci.py (no network)."""

import http.client
import importlib.util
import io
import json
import pathlib
import urllib.error
import urllib.parse
from datetime import UTC, datetime, timedelta
from email.message import Message
from itertools import pairwise

import pytest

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


def test_star_counts_every_job_and_exact_name_does_not():
    runs = [{"id": 1, "created_at": "2026-12-20T00:00:00Z", "updated_at": "2026-12-20T00:10:00Z"}]
    jobs = {
        1: [
            job("2026-12-20T00:00:00Z", "2026-12-20T00:10:00Z", name="plan"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:05:00Z", "cancelled", name="build (a)"),
            job("2026-12-20T00:00:00Z", "2026-12-20T00:02:00Z", name="build (b)"),
        ]
    }
    every = m.summarize(runs, jobs, "*", 7)
    assert every["jobs"] == 3 and every["cancelled"] == 1
    assert every["job_minutes"] == 17.0  # cancelled minutes included
    exact = m.summarize(runs, jobs, "plan", 7)
    assert exact["jobs"] == 1 and exact["job_minutes"] == 10.0
    assert m.summarize(runs, jobs, "build", 7)["jobs"] == 0


def fake_listing(monkeypatch, runs, total_count=None):
    """Serve the runs listing like GitHub: `created` is inclusive at both ends."""
    ranges = []

    def api_get(url, token):
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query)
        if parts.path.endswith("/jobs"):
            return {"jobs": [job("2026-12-20T00:00:00Z", "2026-12-20T00:01:00Z", name="any")]}
        lo, hi = map(m.parse_ts, query["created"][0].split(".."))
        page = int(query["page"][0])
        if page == 1:
            ranges.append((lo, hi))
        hits = [r for r in runs if lo <= m.parse_ts(r["created_at"]) <= hi]
        count = len(hits) if total_count is None else total_count
        return {"total_count": count, "workflow_runs": hits[(page - 1) * 100 : page * 100]}

    monkeypatch.setattr(m, "api_get", api_get)
    return ranges


def test_collect_lists_each_day_without_gaps_or_double_counting(monkeypatch):
    start = CUT - timedelta(days=7)
    # One run an hour over both windows, so every day boundary holds a run, plus
    # one just outside each end.
    runs = [
        {"id": h, "created_at": m.fmt_ts(start + timedelta(hours=h))}
        for h in range(-1, 14 * 24 + 1)
    ]
    ranges = fake_listing(monkeypatch, runs)
    report = m.collect("o/r", "package-factory.yml", "*", CUT, 7, None)

    assert len(ranges) == 14
    assert ranges[0][0] == start and ranges[-1][1] == CUT + timedelta(days=7)
    assert all(hi - lo == timedelta(days=1) for lo, hi in ranges)
    assert all(prev[1] == cur[0] for prev, cur in pairwise(ranges))
    for side in ("before", "after"):
        assert report[side]["runs"] == 7 * 24
        assert report[side]["job_minutes"] == 7 * 24


def test_collect_refuses_a_day_over_the_listing_cap(monkeypatch):
    fake_listing(monkeypatch, [], total_count=1001)
    with pytest.raises(RuntimeError, match="1000"):
        m.collect("o/r", "package-factory.yml", "*", CUT, 7, None)


class BrokenBody(io.BytesIO):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def read(self, *args):
        raise self.error


def fake_http(monkeypatch, replies):
    """urlopen yields each reply: (status, headers) or an exception raises, None succeeds.

    A ("body", exception) reply opens fine and raises while the body is read.
    """
    replies, sleeps = iter(replies), []

    def urlopen(req, timeout):
        reply = next(replies)
        if reply is None:
            return io.BytesIO(b'{"ok": true}')
        if isinstance(reply, Exception):
            raise reply
        status, headers = reply
        if status == "body":
            return BrokenBody(headers)
        msg = Message()
        for key, value in headers.items():
            msg[key] = value
        raise urllib.error.HTTPError(req.full_url, status, "nope", msg, io.BytesIO(b""))

    monkeypatch.setattr(m.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(m.time, "sleep", sleeps.append)
    monkeypatch.setattr(m.time, "time", lambda: 1000.0)
    monkeypatch.setattr(m, "_slept", 0.0)
    return sleeps


@pytest.mark.parametrize(
    ("status", "headers", "wait"),
    [
        (429, {"Retry-After": "30"}, 31),
        (403, {"Retry-After": "30", "x-ratelimit-remaining": "12"}, 31),
        (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1600"}, 601),
        (429, {"x-ratelimit-reset": "1600"}, 601),
        (429, {"x-ratelimit-reset": "900"}, 1),  # reset already passed
    ],
)
def test_api_get_waits_out_a_rate_limit(monkeypatch, status, headers, wait):
    sleeps = fake_http(monkeypatch, [(status, headers), None])
    assert m.api_get("https://api.invalid/x", None) == {"ok": True}
    assert sleeps == [wait]


@pytest.mark.parametrize(
    ("status", "headers"),
    [
        # GitHub sends x-ratelimit-reset on every reply, permission errors too.
        (403, {"x-ratelimit-remaining": "4999", "x-ratelimit-reset": "1600"}),
        (403, {}),
        (404, {"Retry-After": "1"}),
        (429, {"Retry-After": str(m.MAX_SLEEP + 1)}),  # cannot fit the job
    ],
)
def test_api_get_fails_at_once_when_waiting_cannot_help(monkeypatch, status, headers):
    sleeps = fake_http(monkeypatch, [(status, headers), None])
    with pytest.raises(urllib.error.HTTPError):
        m.api_get("https://api.invalid/x", None)
    assert sleeps == []


def test_api_get_retries_are_bounded(monkeypatch):
    sleeps = fake_http(monkeypatch, [(429, {"Retry-After": "1"})] * 50)
    with pytest.raises(urllib.error.HTTPError):
        m.api_get("https://api.invalid/x", None)
    assert len(sleeps) == m.MAX_RETRIES


def test_sleep_cap_covers_the_whole_measurement(monkeypatch):
    wait = str(m.MAX_SLEEP // 2 + 1)
    sleeps = fake_http(monkeypatch, [(429, {"Retry-After": wait}), None] * 2)
    m.api_get("https://api.invalid/x", None)
    with pytest.raises(urllib.error.HTTPError):
        m.api_get("https://api.invalid/y", None)
    assert len(sleeps) == 1


@pytest.mark.parametrize(
    "failure",
    [
        (500, {}),
        (502, {}),
        (503, {}),
        (504, {}),
        urllib.error.URLError("reset"),
        TimeoutError("timed out"),
        ConnectionResetError("reset"),
        ("body", TimeoutError("timed out")),
        ("body", ConnectionResetError("reset")),
        ("body", http.client.IncompleteRead(b"{")),
    ],
)
def test_api_get_retries_a_transient_failure(monkeypatch, capsys, failure):
    sleeps = fake_http(monkeypatch, [failure, None])
    assert m.api_get("https://api.invalid/x", None) == {"ok": True}
    assert sleeps == [1]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_api_get_gives_up_on_a_persistent_502(monkeypatch):
    sleeps = fake_http(monkeypatch, [(502, {})] * 50)
    with pytest.raises(urllib.error.HTTPError) as err:
        m.api_get("https://api.invalid/x", None)
    assert err.value.code == 502
    assert sleeps == [1, 2, 4, 8]


def test_transient_backoff_counts_against_the_sleep_cap(monkeypatch):
    sleeps = fake_http(monkeypatch, [(502, {})] * 50)
    monkeypatch.setattr(m, "_slept", m.MAX_SLEEP - 2)
    with pytest.raises(urllib.error.HTTPError):
        m.api_get("https://api.invalid/x", None)
    assert sleeps == [1]
