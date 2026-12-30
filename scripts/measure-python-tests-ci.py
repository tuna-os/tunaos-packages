#!/usr/bin/env -S python3 -I
"""Report-only before/after measurement of a CI job (default: Python Tests).

--job '*' measures every job of the workflow.

Reads workflow runs and jobs from the GitHub API (GITHUB_TOKEN), splits them
into the N days before and after a cutover, and prints a markdown table.
Stdlib only. Parsing/aggregation are pure functions over dicts.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

API = "https://api.github.com"
ALL_JOBS = "*"
LIST_CAP = 1000  # GitHub returns at most this many runs per filtered listing
MAX_RETRIES = 3  # rate-limit retries per request
MAX_ATTEMPTS = 5  # tries per request against transient failures
TRANSIENT_STATUS = (500, 502, 503, 504)
MAX_SLEEP = 45 * 60  # seconds over the whole measurement; the CI job has 60 minutes
_slept = 0.0


def parse_ts(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fmt_ts(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def windows(cutover, days):
    d = timedelta(days=days)
    return {"before": (cutover - d, cutover), "after": (cutover, cutover + d)}


def split_runs(runs, cutover, days):
    """Assign runs to the before/after window by created_at."""
    out = {name: [] for name in ("before", "after")}
    for name, (lo, hi) in windows(cutover, days).items():
        for run in runs:
            created = parse_ts(run.get("created_at"))
            if created and lo <= created < hi:
                out[name].append(run)
    return out


def job_seconds(job):
    start, end = parse_ts(job.get("started_at")), parse_ts(job.get("completed_at"))
    if not start or not end:
        return None
    return max((end - start).total_seconds(), 0.0)


def peak_concurrency(jobs):
    events = []
    for job in jobs:
        start, end = parse_ts(job.get("started_at")), parse_ts(job.get("completed_at"))
        if start and end:
            events.append((start, 1))
            events.append((end, -1))
    # ends sort before starts at the same instant: touching is not overlapping
    events.sort(key=lambda e: (e[0], e[1]))
    cur = peak = 0
    for _, delta in events:
        cur += delta
        peak = max(peak, cur)
    return peak


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, -(-len(ordered) * pct // 100) - 1)
    return ordered[int(idx)]


def summarize(runs, jobs_by_run, job_name, days):
    """Aggregate one window. jobs_by_run maps run id -> list of job dicts."""
    jobs = [
        j
        for run in runs
        for j in jobs_by_run.get(run["id"], [])
        if job_name == ALL_JOBS or j.get("name") == job_name
    ]
    durations = [s for s in map(job_seconds, jobs) if s is not None]
    completed = [j for j in jobs if j.get("conclusion") in ("success", "failure")]
    failures = [j for j in completed if j["conclusion"] == "failure"]
    walls = []
    for run in runs:
        c, u = parse_ts(run.get("created_at")), parse_ts(run.get("updated_at"))
        if c and u:
            walls.append((u - c).total_seconds())
    minutes = sum(durations) / 60
    return {
        "runs": len(runs),
        "jobs": len(jobs),
        "jobs_per_run": round(len(jobs) / len(runs), 2) if runs else 0.0,
        "job_minutes": round(minutes, 1),
        "job_minutes_per_day": round(minutes / days, 1) if days else 0.0,
        "median_job_min": round(statistics.median(durations) / 60, 2) if durations else 0.0,
        "p90_job_min": round(percentile(durations, 90) / 60, 2),
        "failure_rate": round(len(failures) / len(completed), 4) if completed else 0.0,
        "completed": len(completed),
        "failed": len(failures),
        "cancelled": sum(1 for j in jobs if j.get("conclusion") == "cancelled"),
        "skipped": sum(1 for j in jobs if j.get("conclusion") == "skipped"),
        "median_wall_min": round(statistics.median(walls) / 60, 2) if walls else 0.0,
        "p90_wall_min": round(percentile(walls, 90) / 60, 2),
        "peak_concurrent": peak_concurrency(jobs),
    }


ROWS = [
    ("Runs", "runs"),
    ("Matching jobs", "jobs"),
    ("Jobs per run", "jobs_per_run"),
    ("Total job-minutes", "job_minutes"),
    ("Job-minutes per day", "job_minutes_per_day"),
    ("Median job duration (min)", "median_job_min"),
    ("p90 job duration (min)", "p90_job_min"),
    ("Failure rate (failure / completed)", "failure_rate"),
    ("Cancelled jobs", "cancelled"),
    ("Skipped jobs", "skipped"),
    ("Median run wall time (min)", "median_wall_min"),
    ("p90 run wall time (min)", "p90_wall_min"),
    ("Peak concurrent slots", "peak_concurrent"),
]


def render(report):
    b, a = report["before"], report["after"]
    lines = [
        f"### {report['job']} ({report['workflow']}), cutover {report['cutover']}, "
        f"{report['days']} days each side",
        "",
        "| Metric | Before | After |",
        "|---|---|---|",
    ]
    for label, key in ROWS:
        lines.append(f"| {label} | {b[key]} | {a[key]} |")
    return "\n".join(lines) + "\n"


def rate_limit_wait(err):
    """Seconds to wait before retrying a rate-limited reply, None for other errors."""
    if err.code not in (403, 429):
        return None
    retry_after = err.headers.get("Retry-After", "")
    if retry_after.isdigit():
        return int(retry_after) + 1
    # Every reply carries x-ratelimit-reset, so a 403 is a rate limit only
    # when nothing remains; otherwise it is a permission error.
    reset = err.headers.get("x-ratelimit-reset", "")
    if reset.isdigit() and (err.code == 429 or err.headers.get("x-ratelimit-remaining") == "0"):
        return max(int(reset) - time.time(), 0) + 1
    return None


def api_get(url, token):
    """GET JSON, waiting out rate limits and retrying transient failures."""
    global _slept
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    retries = failures = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:  # a URLError subclass, so first
            wait = rate_limit_wait(err)
            if wait is not None:
                if retries >= MAX_RETRIES or _slept + wait > MAX_SLEEP:
                    raise
                retries += 1
                print(f"rate limited (HTTP {err.code}), waiting {wait:.0f}s", file=sys.stderr)
            else:
                failures += 1
                wait = 2 ** (failures - 1)
                if (
                    err.code not in TRANSIENT_STATUS
                    or failures >= MAX_ATTEMPTS
                    or _slept + wait > MAX_SLEEP
                ):
                    raise
                print(f"HTTP {err.code}, retrying in {wait}s", file=sys.stderr)
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.IncompleteRead,  # connection dropped mid-body
        ) as err:
            failures += 1
            wait = 2 ** (failures - 1)
            if failures >= MAX_ATTEMPTS or _slept + wait > MAX_SLEEP:
                raise
            print(f"{err!r}, retrying in {wait}s", file=sys.stderr)
        time.sleep(wait)
        _slept += wait


def paged(url, key, token):
    items, page = [], 1
    while True:
        sep = "&" if "?" in url else "?"
        data = api_get(f"{url}{sep}per_page=100&page={page}", token)
        if key == "workflow_runs" and data.get("total_count", 0) > LIST_CAP:
            raise RuntimeError(f"over {LIST_CAP} runs, listing would be truncated: {url}")
        batch = data.get(key, [])
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def collect(repo, workflow, job_name, cutover, days, token):
    win = windows(cutover, days)
    runs = []
    for name in ("before", "after"):
        # One day per listing keeps a busy workflow under LIST_CAP. Days share
        # their boundary second; the id check below drops the duplicates.
        for day in range(days):
            lo = win[name][0] + timedelta(days=day)
            created = f"{fmt_ts(lo)}..{fmt_ts(lo + timedelta(days=1))}"
            runs.extend(
                paged(
                    f"{API}/repos/{repo}/actions/workflows/{workflow}/runs?created={created}",
                    "workflow_runs",
                    token,
                )
            )
    seen = set()
    runs = [r for r in runs if not (r["id"] in seen or seen.add(r["id"]))]
    split = split_runs(runs, cutover, days)
    jobs_by_run = {}
    for run in split["before"] + split["after"]:
        jobs_by_run[run["id"]] = paged(
            f"{API}/repos/{repo}/actions/runs/{run['id']}/jobs?filter=latest", "jobs", token
        )
    return {
        "repo": repo,
        "workflow": workflow,
        "job": job_name,
        "cutover": fmt_ts(cutover),
        "days": days,
        "before": summarize(split["before"], jobs_by_run, job_name, days),
        "after": summarize(split["after"], jobs_by_run, job_name, days),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", default="tuna-os/tunaos-packages")
    p.add_argument("--workflow", default="lint.yml")
    p.add_argument("--job", default="Python Tests")
    p.add_argument("--cutover", default="2026-12-19T01:11:09Z")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--json", dest="json_out")
    args = p.parse_args(argv)
    cutover = parse_ts(args.cutover)
    if cutover.tzinfo is None:
        cutover = cutover.replace(tzinfo=UTC)
    report = collect(
        args.repo, args.workflow, args.job, cutover, args.days, os.environ.get("GITHUB_TOKEN")
    )
    table = render(report)
    print(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(table)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
