#!/usr/bin/env python3
"""Aggregate per-cell outcomes into the Package factory gate summary (#489).

`scripts/gate-shard-results.py` evaluates shard-level pass/fail and
continuation superseding without hitting the GitHub API. When any shard fails
(or child batches were dispatched), this script inspects the failed cell jobs
so `Package factory gate` names every `upstream-fetch` cell as
`upstream unavailable (infra)` with its upstream host, and keeps them separate
from build failures.

This script writes to `$GITHUB_STEP_SUMMARY` and emits `::error` annotations
for unsuperseded upstream-unavailable cells. If it cannot inspect dispatched
child batches, the summary fails closed because their results are unverified.
It exits 0 so the preceding gate checks stay authoritative.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import zipfile
from collections import deque
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from github_api import API_VERSION  # noqa: E402

LIMIT = 4 * 1024 * 1024
MAX_LOG_READ_BYTES = 512 * 1024 * 1024
MAX_LOG_TAIL_BYTES = 4 * 1024 * 1024
MAX_LOG_MARKER_LINES = 50
MAX_LOG_MARKER_LINE_BYTES = 64 * 1024
BUILD_STEP_NAME = "Build on an exact miss"
BUILD_STEP_NAMES = {
    BUILD_STEP_NAME,
    "Build the shared closure",
    "Build this owner's packages",
}
FANOUT_FAIL_STEP = "Fail an incomplete fan-out"
JOB_NAME_RE = re.compile(r"^build-(?P<shard>\d+)\s*/\s*(?P<cell>.+)$")
FANOUT_JOB_RE = re.compile(
    r"^(?:hummingbird-fanout(?:\s*\([^)]*\))?\s*/\s*)?"
    r"(?P<cell>.+?)\s+(?P<unit>shared|gnome|kde|cosmic|niri|xfce|tuna|overlay|collect)$"
)
UPSTREAM_MARKER_RE = re.compile(
    r"\bTUNAOS_UPSTREAM_UNAVAILABLE\s+cell=(?P<cell>\S+)\s+host=(?P<host>\S+)"
)
STEP_GROUP_HINTS: tuple[tuple[str, str], ...] = (
    ("Validate package installation and smoke contract", "verify-package-factory-cell.sh"),
    ("Pull the declared build image", "pull-container-image.sh"),
    ("Materialise the consumed utah-packages repo", "materialize-consumed-repo.py"),
    ("Install native build tools on an exact miss", "apt-get"),
    ("Install native build tools", "apt-get"),
    ("Restore source downloads", "tideforge-source-cache"),
)


def _load_sibling(name: str, filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_int(value: str | int, default: int = 0) -> int:
    try:
        return int(str(value).strip() or default)
    except ValueError:
        return default


def _validate_repo(repo: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError(f"invalid repository name: {repo!r}")
    return repo


def api_json(repo: str, endpoint: str) -> dict:
    """Bounded JSON GET against this repository's GitHub Actions API."""
    repo = _validate_repo(repo)
    if not endpoint.startswith(f"repos/{repo}/actions/"):
        raise ValueError(f"unapproved Actions API endpoint: {endpoint!r}")
    command = [
        "gh", "api", "--hostname", "github.com",
        "-H", f"X-GitHub-Api-Version: {API_VERSION}",
        endpoint,
    ]

    def limits() -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))

    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run(
            command, stdout=output, stderr=errors, timeout=60, preexec_fn=limits,
        )
        if result.returncode:
            raise ValueError(f"GitHub API request failed for {endpoint}")
        output.seek(0)
        raw = output.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError(f"oversized API response for {endpoint}")
    return json.loads(raw)


def api_raw(repo: str, endpoint: str) -> bytes:
    """Bounded binary GET against this repository's GitHub Actions API."""
    repo = _validate_repo(repo)
    if not endpoint.startswith(f"repos/{repo}/actions/"):
        raise ValueError(f"unapproved Actions API endpoint: {endpoint!r}")
    command = [
        "gh", "api", "--hostname", "github.com",
        "-H", f"X-GitHub-Api-Version: {API_VERSION}",
        endpoint,
    ]

    def limits() -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))

    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run(
            command, stdout=output, stderr=errors, timeout=60, preexec_fn=limits,
        )
        if result.returncode:
            raise ValueError(f"GitHub API request failed for {endpoint}")
        output.seek(0)
        raw = output.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError(f"oversized binary API response for {endpoint}")
    return raw


def fetch_job_log(repo: str, job_id: int) -> str:
    """Stream a failed job's log, keeping any marker lines plus a bounded tail.

    Build-chain jobs can run for hours and emit tens of megabytes of output,
    while the upstream failure marker or failing-step output sits at the end.
    """
    repo = _validate_repo(repo)
    if isinstance(job_id, bool) or not isinstance(job_id, int) or job_id < 1:
        raise ValueError(f"invalid job id: {job_id!r}")
    endpoint = f"repos/{repo}/actions/jobs/{job_id}/logs"
    command = [
        "gh", "api", "--hostname", "github.com",
        "-H", f"X-GitHub-Api-Version: {API_VERSION}",
        endpoint,
    ]
    tail_chunks: deque[bytes] = deque()
    tail_bytes = 0
    total_read = 0
    marker_lines: list[str] = []
    marker_line_set: set[str] = set()
    pending_line = ""
    truncated = False
    rc: int | None = None

    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=errors,
        )
        assert proc.stdout is not None
        try:
            while total_read < MAX_LOG_READ_BYTES:
                chunk = proc.stdout.read(min(65536, MAX_LOG_READ_BYTES - total_read))
                if not chunk:
                    break
                total_read += len(chunk)
                tail_chunks.append(chunk)
                tail_bytes += len(chunk)
                while tail_bytes > MAX_LOG_TAIL_BYTES:
                    dropped = tail_chunks.popleft()
                    excess = tail_bytes - MAX_LOG_TAIL_BYTES
                    if len(dropped) > excess:
                        retained = dropped[excess:]
                        tail_chunks.appendleft(retained)
                        tail_bytes -= excess
                    else:
                        tail_bytes -= len(dropped)
                text = pending_line + chunk.decode("utf-8", errors="replace")
                lines = text.splitlines(keepends=True)
                pending_line = ""
                if lines and not lines[-1].endswith(("\n", "\r")):
                    pending_line = lines.pop()[-MAX_LOG_MARKER_LINE_BYTES:]
                for match in UPSTREAM_MARKER_RE.finditer(text):
                    marker = match.group(0)
                    if marker not in marker_line_set and len(marker_lines) < MAX_LOG_MARKER_LINES:
                        marker_line_set.add(marker)
                        marker_lines.append(marker)
            if total_read >= MAX_LOG_READ_BYTES:
                truncated = True
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                proc.wait(timeout=10)
            else:
                rc = proc.wait(timeout=60)
        except Exception:
            if proc.poll() is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            proc.wait(timeout=10)
            raise
        finally:
            proc.stdout.close()
    if not truncated and rc != 0:
        raise ValueError(f"GitHub API job log request failed for job {job_id}")
    tail_text = b"".join(tail_chunks).decode("utf-8", errors="replace")
    if marker_lines:
        return "\n".join(marker_lines) + "\n" + tail_text
    return tail_text


def list_run_jobs(repo: str, run_id: int, attempt: int) -> list[dict]:
    jobs: list[dict] = []
    for page in range(1, 21):
        resp = api_json(
            repo,
            f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100&page={page}",
        )
        rows = resp.get("jobs")
        if not isinstance(rows, list):
            raise ValueError(f"invalid jobs inventory for run {run_id}")
        jobs.extend(row for row in rows if isinstance(row, dict))
        if len(rows) < 100:
            break
    return jobs


def fetch_artifact_json(repo: str, run_id: int, artifact_name: str, inner_file: str) -> dict | None:
    documents = []
    for page in range(1, 11):
        resp = api_json(
            repo,
            f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100&page={page}",
        )
        rows = resp.get("artifacts")
        if not isinstance(rows, list):
            return None
        documents.extend(
            row for row in rows
            if isinstance(row, dict) and row.get("name") == artifact_name
        )
        if len(rows) < 100:
            break
    if len(documents) != 1 or documents[0].get("expired") is not False:
        return None
    size = _as_int(documents[0].get("size_in_bytes", 0))
    if size <= 0 or size > LIMIT:
        return None
    raw_zip = api_raw(repo, f"repos/{repo}/actions/artifacts/{int(documents[0]['id'])}/zip")
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
        if inner_file not in archive.namelist():
            return None
        info = archive.getinfo(inner_file)
        if info.file_size > LIMIT or info.flag_bits & 1:
            return None
        return json.loads(archive.read(info))


def extract_failing_step_log(log_text: str, failing_steps: list[str]) -> str:
    """Isolate the failing non-build step's log slice when step markers exist.

    Prevents an earlier transient upstream warning in a succeeded build step
    from bleeding into a later verification step's failure classification.
    """
    for step_name, hint in STEP_GROUP_HINTS:
        if step_name in failing_steps:
            idx = -1
            pos = 0
            for line in log_text.splitlines(keepends=True):
                if "##[group]Run " in line and hint in line:
                    idx = pos
                pos += len(line)
            if idx >= 0:
                return log_text[idx:]
    return log_text


def classify_failed_job(
    repo: str, cell_id: str, job: dict, classifier,
) -> tuple[str, str | None]:
    """Classify a failed cell job as ('upstream-fetch', host) or ('build-failure', None)."""
    log_text = fetch_job_log(repo, int(job["id"]))
    matches = list(UPSTREAM_MARKER_RE.finditer(log_text))
    if matches:
        last = matches[-1]
        return "upstream-fetch", last.group("host")

    failing_steps = [
        str(step.get("name") or "")
        for step in (job.get("steps") or [])
        if isinstance(step, dict) and step.get("conclusion") == "failure"
    ]
    if len(failing_steps) == 1 and failing_steps[0] in BUILD_STEP_NAMES:
        # run-cell-with-upstream-retry.sh already classified attempt 2's logs
        # locally and declined to emit TUNAOS_UPSTREAM_UNAVAILABLE.
        return "build-failure", None

    step_log = extract_failing_step_log(log_text, failing_steps)
    cls, _, _ = classifier.classify(step_log)
    if cls == "upstream-fetch":
        return "upstream-fetch", classifier.upstream_host(step_log)
    return "build-failure", None


def superseded_map(
    counts: list[int],
    results: list[str],
    per_shard: list[list[dict]],
    gate_mod,
) -> dict[tuple[int, str], int]:
    """Map (shard_idx, cell_id) -> later_shard_idx when a continuation succeeded."""
    out: dict[tuple[int, str], int] = {}
    for index in range(len(per_shard)):
        if counts[index] <= 0 or results[index] == "success":
            continue
        later_by_key: dict[str, int] = {}
        for later in range(index + 1, len(per_shard)):
            if counts[later] > 0 and results[later] == "success":
                for cell in per_shard[later]:
                    later_by_key.setdefault(gate_mod.chain_key(cell), later)
        for cell in per_shard[index]:
            cid = str(cell.get("id") or "")
            key = gate_mod.chain_key(cell)
            if cid and key in later_by_key:
                out[(index, cid)] = later_by_key[key]
    return out


def collect_run_failures(
    repo: str,
    run_id: int,
    attempt: int,
    counts: list[int],
    results: list[str],
    per_shard: list[list[dict]],
    gate_mod,
    classifier,
    jobs: list[dict] | None = None,
) -> dict:
    """Inspect one Package Factory run's jobs and classify any failed cells."""
    superseded = superseded_map(counts, results, per_shard, gate_mod)
    planned_by_id: dict[str, int] = {}
    for shard_idx, shard_cells in enumerate(per_shard):
        for cell in shard_cells:
            cid = str(cell.get("id") or "")
            if cid:
                planned_by_id[cid] = shard_idx

    if jobs is None:
        jobs = list_run_jobs(repo, run_id, attempt)
    upstream_failures: list[dict] = []
    build_failures: list[dict] = []
    cancelled: list[dict] = []
    superseded_failures: list[dict] = []
    passed = 0

    for job in jobs:
        name = str(job.get("name") or "")
        match = JOB_NAME_RE.match(name)
        if match:
            shard_idx = int(match.group("shard"))
            cell_id = match.group("cell").strip()
        elif name in planned_by_id:
            shard_idx = planned_by_id[name]
            cell_id = name
        else:
            continue

        conclusion = str(job.get("conclusion") or "")
        if conclusion == "success":
            passed += 1
            continue
        if conclusion == "cancelled":
            entry = {
                "cell": cell_id,
                "shard": f"build-{shard_idx}",
                "superseded_by": superseded.get((shard_idx, cell_id)),
            }
            if entry["superseded_by"] is not None:
                superseded_failures.append({**entry, "kind": "cancelled", "host": None})
            else:
                cancelled.append(entry)
            continue
        if conclusion != "failure":
            continue

        kind, host = classify_failed_job(repo, cell_id, job, classifier)
        later = superseded.get((shard_idx, cell_id))
        entry = {
            "cell": cell_id,
            "shard": f"build-{shard_idx}",
            "host": host,
            "superseded_by": later,
        }
        if later is not None:
            superseded_failures.append({**entry, "kind": kind})
        elif kind == "upstream-fetch":
            upstream_failures.append(entry)
        else:
            build_failures.append(entry)

    return {
        "passed": passed,
        "upstream_failures": upstream_failures,
        "build_failures": build_failures,
        "cancelled": cancelled,
        "superseded_failures": superseded_failures,
    }


def collect_fanout_failures(
    repo: str,
    fanout_cells: list[dict],
    jobs: list[dict],
    classifier,
) -> dict:
    """Inspect Hummingbird fan-out jobs and classify failures by unit."""
    planned_ids = {str(cell.get("id") or "") for cell in fanout_cells if cell.get("id")}
    by_cell: dict[str, list[tuple[str, dict]]] = {}
    for job in jobs:
        name = str(job.get("name") or "")
        if JOB_NAME_RE.match(name):
            continue
        match = FANOUT_JOB_RE.match(name)
        if not match:
            continue
        cell_id = match.group("cell").strip()
        unit = match.group("unit")
        if planned_ids and cell_id not in planned_ids:
            continue
        if not planned_ids and not name.startswith("hummingbird-fanout"):
            continue
        by_cell.setdefault(cell_id, []).append((unit, job))

    passed = 0
    upstream_failures: list[dict] = []
    build_failures: list[dict] = []
    cancelled: list[dict] = []

    for cell_id, unit_jobs in sorted(by_cell.items()):
        other_failed = any(
            unit != "collect" and str(job.get("conclusion") or "") in ("failure", "cancelled")
            for unit, job in unit_jobs
        )
        collect_ok = any(
            unit == "collect" and str(job.get("conclusion") or "") == "success"
            for unit, job in unit_jobs
        )
        if collect_ok and not other_failed:
            passed += 1
            continue
        for unit, job in unit_jobs:
            conclusion = str(job.get("conclusion") or "")
            if conclusion == "cancelled":
                cancelled.append({
                    "cell": cell_id,
                    "shard": f"hummingbird-fanout ({unit})",
                    "superseded_by": None,
                })
                continue
            if conclusion != "failure":
                continue
            failing_steps = [
                str(step.get("name") or "")
                for step in (job.get("steps") or [])
                if isinstance(step, dict) and step.get("conclusion") == "failure"
            ]
            if unit == "collect" and other_failed and failing_steps == [FANOUT_FAIL_STEP]:
                continue
            kind, host = classify_failed_job(repo, cell_id, job, classifier)
            entry = {
                "cell": cell_id,
                "shard": f"hummingbird-fanout ({unit})",
                "host": host,
                "superseded_by": None,
            }
            if kind == "upstream-fetch":
                upstream_failures.append(entry)
            else:
                build_failures.append(entry)

    return {
        "passed": passed,
        "upstream_failures": upstream_failures,
        "build_failures": build_failures,
        "cancelled": cancelled,
    }


def render_summary(
    *,
    plan_result: str,
    total_planned: int,
    gate_ok: bool,
    shard_notes: list[str],
    passed: int,
    upstream_failures: list[dict],
    build_failures: list[dict],
    cancelled: list[dict],
    superseded_failures: list[dict],
    inspection_error: str | None = None,
    batch_verification_error: str | None = None,
) -> str:
    lines: list[str] = ["## Package factory gate", ""]

    if plan_result != "success":
        lines.append(f"Result: **failed** (plan did not succeed: `{plan_result or 'missing'}`).")
        return "\n".join(lines) + "\n"

    if total_planned == 0:
        lines.append("Result: **passed** (0 package action(s) planned).")
        return "\n".join(lines) + "\n"

    if gate_ok and not upstream_failures and not build_failures and not cancelled:
        summary = (
            f"Result: **passed** ({total_planned} cell(s) planned: "
            f"{passed} passed, 0 upstream unavailable (infra), 0 build failure(s))"
        )
        if superseded_failures:
            summary += f" — {len(superseded_failures)} earlier shard failure(s) superseded"
        lines.append(summary)
    else:
        status = "passed" if gate_ok else "failed"
        parts = [
            f"{passed} passed",
            f"{len(upstream_failures)} upstream unavailable (infra)",
            f"{len(build_failures)} build failure(s)",
        ]
        if cancelled:
            parts.append(f"{len(cancelled)} cancelled")
        lines.append(
            f"Result: **{status}** ({total_planned} cell(s) planned: {', '.join(parts)})"
        )

    if inspection_error:
        lines.extend(["", f"> Warning: could not inspect cell logs ({inspection_error})."])
    if batch_verification_error:
        lines.extend(["", f"> Batch receipt verification failed: {batch_verification_error}."])

    if not gate_ok or upstream_failures or build_failures or cancelled:
        lines.extend(["", "### Upstream unavailable (infra)", ""])
        if upstream_failures:
            lines.extend([
                "These cells failed to read an upstream mirror or registry after bounded retry "
                "and validated nothing; the gate stays red (infra, not a build failure):",
                "",
                "| Cell | Shard | Upstream host | Status |",
                "|---|---|---|---|",
            ])
            for item in upstream_failures:
                host = item.get("host") or "unknown"
                lines.append(
                    f"| `{item['cell']}` | `{item['shard']}` | `{host}` | "
                    f"upstream unavailable (infra): `{host}` |"
                )
        else:
            lines.append("None.")

        lines.extend(["", "### Build failures", ""])
        if build_failures:
            lines.extend([
                "| Cell | Shard | Status |",
                "|---|---|---|",
            ])
            for item in build_failures:
                lines.append(
                    f"| `{item['cell']}` | `{item['shard']}` | failed (build failure) |"
                )
        else:
            lines.append("None.")

        if cancelled:
            lines.extend(["", "### Cancelled", ""])
            lines.extend(["| Cell | Shard | Status |", "|---|---|---|"])
            for item in cancelled:
                lines.append(f"| `{item['cell']}` | `{item['shard']}` | cancelled |")

    if superseded_failures:
        lines.extend(["", "### Superseded by continuation", ""])
        for item in superseded_failures:
            detail = (
                f"upstream unavailable (infra): `{item['host']}`"
                if item.get("kind") == "upstream-fetch"
                else item.get("kind", "failed")
            )
            lines.append(
                f"- `{item['cell']}` (`{item['shard']}`): {detail} "
                f"(superseded by `build-{item['superseded_by']}`)"
            )

    if shard_notes:
        lines.extend(["", "### Shard evaluation", ""])
        for note in shard_notes:
            lines.append(f"- {note}")

    return "\n".join(lines) + "\n"


def _evaluate_child_batches(
    repo: str,
    run_id: int,
    attempt: int,
    gate_mod,
    classifier,
) -> tuple[bool, int, int, list[dict], list[dict], list[dict], list[dict]]:
    dispatches = fetch_artifact_json(
        repo, run_id, f"factory-batch-dispatch-attempt{attempt}", "factory-batch-dispatch.json",
    )
    if not dispatches or not isinstance(dispatches.get("batches"), list):
        return False, 0, 0, [], [], [], []

    all_ok = True
    passed = 0
    total_planned = 0
    upstream: list[dict] = []
    build: list[dict] = []
    cancelled: list[dict] = []
    superseded: list[dict] = []

    for batch in dispatches["batches"]:
        child_id = _as_int(batch.get("runId", 0))
        batch_idx = _as_int(batch.get("batchIndex", 0))
        batch_cells = batch.get("cells") or []
        if isinstance(batch_cells, list):
            total_planned += len(batch_cells)
        if child_id < 1:
            all_ok = False
            continue
        run_doc = api_json(repo, f"repos/{repo}/actions/runs/{child_id}")
        child_attempt = _as_int(run_doc.get("run_attempt", 1), 1)
        if run_doc.get("status") == "completed" and run_doc.get("conclusion") == "success":
            passed += len(batch_cells)
            continue
        all_ok = False
        plan_doc = fetch_artifact_json(
            repo, child_id, f"factory-plan-{batch_idx}-attempt{child_attempt}", "factory-plan.json",
        )
        if plan_doc and isinstance(plan_doc.get("shards"), list):
            shards = plan_doc["shards"]
            per_shard = [list(shards[i]) if i < len(shards) else [] for i in range(gate_mod.SHARDS)]
            counts = [len(s) for s in per_shard]
        else:
            per_shard = [[{"id": str(cid), "engine": "tideforge"} for cid in batch_cells], [], []]
            per_shard.extend([[] for _ in range(gate_mod.SHARDS - len(per_shard))])
            counts = [len(s) for s in per_shard]

        jobs = list_run_jobs(repo, child_id, child_attempt)
        job_conclusions: dict[tuple[int, str], str] = {}
        for job in jobs:
            match = JOB_NAME_RE.match(str(job.get("name") or ""))
            if match:
                key = (int(match.group("shard")), match.group("cell").strip())
            else:
                cell_name = str(job.get("name") or "")
                key = next(
                    (
                        (shard_idx, str(cell.get("id") or ""))
                        for shard_idx, shard in enumerate(per_shard)
                        for cell in shard
                        if str(cell.get("id") or "") == cell_name
                    ),
                    (-1, ""),
                )
            if key[0] >= 0:
                job_conclusions[key] = str(job.get("conclusion") or "")
        results = [
            "skipped" if not shard else (
                "success" if all(
                    job_conclusions.get((shard_idx, str(cell.get("id") or ""))) == "success"
                    for cell in shard
                ) else "failure"
            )
            for shard_idx, shard in enumerate(per_shard)
        ]
        child_data = collect_run_failures(
            repo, child_id, child_attempt, counts, results, per_shard, gate_mod, classifier,
            jobs=jobs,
        )
        passed += child_data["passed"]
        upstream.extend(child_data["upstream_failures"])
        build.extend(child_data["build_failures"])
        cancelled.extend(child_data["cancelled"])
        superseded.extend(child_data["superseded_failures"])
        fanout_cells = [
            cell for cell in (plan_doc.get("hummingbird_fanout") or [] if plan_doc else [])
            if isinstance(cell, dict)
        ]
        if fanout_cells:
            fanout_data = collect_fanout_failures(repo, fanout_cells, jobs, classifier)
            passed += fanout_data["passed"]
            upstream.extend(fanout_data["upstream_failures"])
            build.extend(fanout_data["build_failures"])
            cancelled.extend(fanout_data["cancelled"])

    return all_ok, passed, total_planned, upstream, build, cancelled, superseded


def run_summary(env: dict[str, str] | None = None) -> str:
    env = env if env is not None else dict(os.environ)
    gate_mod = _load_sibling("gate_shard_results", "gate-shard-results.py")
    classifier = _load_sibling("classify_chain_failures", "classify-chain-failures.py")

    plan_result = env.get("PLAN", "")
    total_planned = _as_int(env.get("COUNT", "0"))
    counts = [_as_int(env.get(f"COUNT_{i}", "0")) for i in range(gate_mod.SHARDS)]
    results = [env.get(f"SHARD_{i}", "") for i in range(gate_mod.SHARDS)]
    matrices = [env.get(f"MATRIX_{i}", "") for i in range(gate_mod.SHARDS)]
    batch_count = _as_int(env.get("BATCH_COUNT", "1"), 1)
    batch_index = _as_int(env.get("BATCH_INDEX", "0"), 0)
    fanout_count = _as_int(env.get("FANOUT_COUNT", "0"))
    fanout_result = env.get("FANOUT_RESULT", "")
    fanout_cells = gate_mod.cells(env.get("FANOUT_MATRIX", ""))

    gate_ok, shard_notes = gate_mod.evaluate(plan_result, counts, results, matrices)
    per_shard = [gate_mod.cells(m) for m in matrices]
    any_fanout_bad = fanout_count > 0 and fanout_result != "success"
    if any_fanout_bad:
        gate_ok = False
        shard_notes.append(
            f"hummingbird-fanout reported '{fanout_result or 'missing'}' for {fanout_count} cell(s)"
        )

    if plan_result != "success" or total_planned == 0:
        return render_summary(
            plan_result=plan_result,
            total_planned=total_planned,
            gate_ok=gate_ok,
            shard_notes=shard_notes,
            passed=0,
            upstream_failures=[],
            build_failures=[],
            cancelled=[],
            superseded_failures=[],
        )

    any_shard_bad = any(
        counts[i] > 0 and results[i] != "success" for i in range(gate_mod.SHARDS)
    )
    if not any_shard_bad and not any_fanout_bad and (batch_count <= 1 or batch_index != 0):
        return render_summary(
            plan_result=plan_result,
            total_planned=total_planned,
            gate_ok=gate_ok,
            shard_notes=shard_notes,
            passed=total_planned,
            upstream_failures=[],
            build_failures=[],
            cancelled=[],
            superseded_failures=[],
        )

    repo = env.get("GITHUB_REPOSITORY", "")
    run_id = _as_int(env.get("GITHUB_RUN_ID", "0"))
    attempt = _as_int(env.get("GITHUB_RUN_ATTEMPT", "1"), 1)

    passed = 0
    upstream: list[dict] = []
    build: list[dict] = []
    cancelled: list[dict] = []
    superseded: list[dict] = []
    inspection_error: str | None = None
    batch_verification_error: str | None = None

    try:
        jobs = list_run_jobs(repo, run_id, attempt) if (any_shard_bad or any_fanout_bad) else []
        if any_shard_bad:
            data = collect_run_failures(
                repo, run_id, attempt, counts, results, per_shard, gate_mod, classifier,
                jobs=jobs,
            )
            passed += data["passed"]
            upstream.extend(data["upstream_failures"])
            build.extend(data["build_failures"])
            cancelled.extend(data["cancelled"])
            superseded.extend(data["superseded_failures"])
        else:
            passed += max(0, total_planned - fanout_count)

        if any_fanout_bad:
            fanout_data = collect_fanout_failures(repo, fanout_cells, jobs, classifier)
            passed += fanout_data["passed"]
            upstream.extend(fanout_data["upstream_failures"])
            build.extend(fanout_data["build_failures"])
            cancelled.extend(fanout_data["cancelled"])
        elif fanout_count > 0:
            passed += fanout_count

        if batch_count > 1 and batch_index == 0:
            verify_outcome = env.get("BATCH_VERIFY_OUTCOME", "")
            if verify_outcome != "success":
                batch_verification_error = (
                    f"the Require every dispatched batch step ended with "
                    f"`{verify_outcome or 'unknown'}`; dispatched batch receipts are unconfirmed"
                )
                gate_ok = False
            c_ok, c_pass, c_planned, c_up, c_bld, c_can, c_sup = _evaluate_child_batches(
                repo, run_id, attempt, gate_mod, classifier,
            )
            gate_ok = gate_ok and c_ok
            passed += c_pass
            total_planned += c_planned
            upstream.extend(c_up)
            build.extend(c_bld)
            cancelled.extend(c_can)
            superseded.extend(c_sup)
    except (ValueError, subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        inspection_error = str(exc)
        gate_ok = False
        print(f"::warning::Package factory gate summary could not inspect cell logs: {exc}")

    for item in upstream:
        host = item.get("host") or "unknown"
        print(
            f"::error title=upstream unavailable (infra)::"
            f"{item['cell']}: {host} (infra, not a build failure)"
        )

    return render_summary(
        plan_result=plan_result,
        total_planned=total_planned,
        gate_ok=gate_ok,
        shard_notes=shard_notes,
        passed=passed,
        upstream_failures=upstream,
        build_failures=build,
        cancelled=cancelled,
        superseded_failures=superseded,
        inspection_error=inspection_error,
        batch_verification_error=batch_verification_error,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--summary-file", type=Path, default=None)
    args = parser.parse_args(argv)

    summary = run_summary()
    sys.stdout.write(summary)

    target = args.summary_file
    if target is None:
        raw = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
        if raw:
            target = Path(raw)
    if target is not None:
        with target.open("a", encoding="utf-8") as fh:
            fh.write(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
