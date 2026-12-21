"""Long full-chain cells can extend their work through resumable shards.

The continuation's partial artifact is NAMED by base_id so each shard restores
the predecessor's output, and the input-derived action key means a shard that
FINISHES the chain makes every later continuation cache-hit and skip.

The failure modes pinned here are the quiet ones:
  * shards running in parallel again (a continuation racing its predecessor
    for the same partial),
  * the gate passing while an occupied continuation shard failed (a green
    run whose extra hours silently died),
  * continuations leaking onto bounded cells (canary, TIERS-scoped,
    tideforge), which have no partial progress to resume.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-package-factory.py"
FACTORY = ROOT / ".github" / "workflows" / "package-factory.yml"
CELL = ROOT / ".github" / "workflows" / "package-factory-cell.yml"


def plan(selector: str) -> list[list[dict]]:
    proc = subprocess.run(
        [sys.executable, str(PLANNER), "--selector", selector],
        capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr[-1500:]
    payload = json.loads(proc.stdout)
    return [json.loads(m)["include"] for m in payload["matrices"]]


def test_full_chain_cells_continue_into_chained_shards():
    shards = plan("family=hummingbird-desktops")
    assert len(shards) == 6
    assert all(len(shard) <= 200 for shard in shards)
    assert yaml.safe_load(CELL.read_text())["jobs"]["build"]["timeout-minutes"] == 360
    base_ids = {c["id"] for c in shards[0]}
    assert base_ids, "planner selected nothing — the fixture family moved"
    for index, suffix in enumerate(("-c1", "-c2", "-c3", "-c4", "-c5"), 1):
        got = {c["id"]: c.get("base_id") for c in shards[index]}
        for base in base_ids:
            assert f"{base}{suffix}" in got, (
                f"shard {index} lacks a continuation for {base}"
            )
            assert got[f"{base}{suffix}"] == base, (
                "continuation does not carry base_id — the resume step will "
                "look for a partial artifact that nothing uploads"
            )


def test_non_hummingbird_chains_keep_the_existing_continuation_depth():
    shards = plan("family=gnome50")
    base_ids = {c["id"] for c in shards[0]}
    assert base_ids, "planner selected nothing — the fixture family moved"
    for index, suffix in ((1, "-c1"), (2, "-c2")):
        got = {c["id"] for c in shards[index]}
        assert {f"{base}{suffix}" for base in base_ids} <= got
    assert not any(c["id"].endswith(("-c3", "-c4", "-c5"))
                   for shard in shards[3:] for c in shard)


def plan_args(*args: str) -> list[list[dict]]:
    proc = subprocess.run(
        [sys.executable, str(PLANNER), *args],
        capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr[-1500:]
    payload = json.loads(proc.stdout)
    return [json.loads(m)["include"] for m in payload["matrices"]]


def test_bounded_cells_do_not_continue():
    """A tideforge cell builds one package; nothing to resume.

    Selected via --cell rather than engine=tideforge: the engine selector
    matches ~289 cells, so shards 1-2 legitimately hold OVERFLOW there —
    which the first version of this test misread as leaked continuations.
    """
    shards = plan_args("--cell", "tideforge-libunwind-devel-el10-x86_64")
    assert shards[0], "the fixture cell id no longer exists — pick another"
    assert not shards[1] and not shards[2], (
        "a single-package cell grew continuations"
    )


def test_overflow_packs_around_the_continuations():
    """The full nightly plan fits while shards 1+2 have room for it.

    Overflow claimed shard 1 before its continuations were added: 191
    overflow + 8 continuations left it at 199/200 with shard 2 holding 8,
    and the next recipe to add two cells (gtkgreet eln) made the planner
    refuse the entire run. Every planned cell must land exactly once, no
    shard may exceed 200, and shards 1 and 2 must still carry a
    continuation for every full-chain cell of shard 0.
    """
    shards = plan_args()
    assert all(len(shard) <= 200 for shard in shards)
    base = [c for c in shards[0] if c["engine"] == "build-chain"
            and not c.get("tiers") and not c.get("canary")]
    for index, suffix in ((1, "-c1"), (2, "-c2")):
        ids = {c["id"] for c in shards[index]}
        assert {f"{c['id']}{suffix}" for c in base} <= ids
    planned = [c["id"] for shard in shards for c in shard if "base_id" not in c]
    assert len(planned) == len(set(planned))


def test_canary_cells_do_not_continue():
    """Canaries are bounded by construction: canary_cells() rewrites the id
    to -canary and sets tiers=canary_tiers, and a cell with TIERS set asked
    for a bounded slice — nothing to continue."""
    changed = ROOT / ".factory-test-changed"  # a path affecting no single format
    changed.write_text(".github/workflows/package-factory-cell.yml\n")
    try:
        shards = plan_args("--canary-common", "--changed-files", str(changed))
    finally:
        changed.unlink()
    canaries = [c for c in shards[0] if c["id"].endswith("-canary")]
    assert canaries, "canary-common selected no canaries — fixture moved"
    # Full-chain cells in the same plan MAY continue (a continuation of a
    # completed cell cache-hits its action key and skips in seconds, so it is
    # a cheap no-op). The property that matters is narrower: a TIERS-bounded
    # canary must never be extended past the slice it asked for.
    canary_ids = {c["id"] for c in canaries}
    leaked = [c for shard in shards[1:] for c in shard
              if c.get("base_id") in canary_ids]
    assert not leaked, f"bounded canaries grew continuations: {[c['id'] for c in leaked]}"


def _jobs() -> dict:
    return yaml.safe_load(FACTORY.read_text())["jobs"]


def test_the_shards_are_chained_not_parallel():
    jobs = _jobs()
    assert "build-0" in jobs["build-1"]["needs"], (
        "build-1 no longer waits for build-0 — a continuation racing its "
        "predecessor for the same partial artifact"
    )
    for index in range(2, 6):
        assert f"build-{index - 1}" in jobs[f"build-{index}"]["needs"]


def test_the_shard_conditions_read_occupancy_not_overflow_count():
    jobs = _jobs()
    for index in range(1, 6):
        name, key = f"build-{index}", f"count_{index}"
        cond = jobs[name].get("if", "")
        assert key in cond, (
            f"{name} is still gated on the >200 overflow count; continuation "
            "cells would put work there that the condition never runs"
        )
        assert "!cancelled()" in cond, (
            f"{name} skips when any build-0 cell fails — one unrelated red "
            "cell throwing away the day's remaining chain hours"
        )


def test_the_partial_is_named_by_base_id_and_overwritable():
    text = CELL.read_text()
    assert "${{ matrix.base_id || matrix.id }}-partial" in text, (
        "the partial artifact is no longer named by base_id; continuation "
        "shards will upload disjoint partials and resume none of them"
    )
    steps = yaml.safe_load(text)["jobs"]["build"]["steps"]
    partial = next(s for s in steps
                   if "-partial" in str((s.get("with") or {}).get("name", "")))
    assert partial["with"].get("overwrite") is True, (
        "without overwrite the second shard's partial upload fails on the "
        "duplicate name and the third shard resumes stale work"
    )


def test_the_restore_searches_by_base_id():
    text = CELL.read_text()
    assert '--cell-id "${MATRIX_BASE_ID_OR_ID}"' in text
    assert "MATRIX_BASE_ID_OR_ID: ${{ matrix.base_id || matrix.id }}" in text


def _gate_script() -> str:
    """Find the continuation gate command among other orchestration steps."""
    steps = _jobs()["gate"]["steps"]
    return next(s["run"] for s in steps if "gate-shard-results.py" in s.get("run", ""))


def _chain(cell_id: str, depth: int = 2) -> tuple[str, ...]:
    """The six matrices the planner emits for one full-chain cell."""
    return tuple(
        json.dumps({"include": [] if index > depth else [{
            "id": cell_id if index == 0 else f"{cell_id}-c{index}",
            **({"base_id": cell_id} if index else {}),
        }]})
        for index in range(6)
    )


def _run_gate(**env) -> subprocess.CompletedProcess:
    gate_env = {
        f"COUNT_{index}": "0" for index in range(6)
    }
    gate_env.update({
        f"SHARD_{index}": "skipped" for index in range(6)
    })
    gate_env.update({
        f"MATRIX_{index}": '{"include":[]}' for index in range(6)
    })
    gate_env.update(env)
    return subprocess.run(
        ["bash", "-c", _gate_script()], env={**os.environ, **gate_env}, cwd=ROOT,
        capture_output=True, text=True, timeout=60,
    )


def test_the_gate_fails_when_the_last_continuation_dies():
    """The case the strictness exists for: nothing runs after build-5, so
    nothing supersedes it, and its failure is the chain extension dying with
    the day's remaining hours."""
    m0, m1, m2, m3, m4, m5 = _chain("hummingbird-x86_64", depth=5)
    proc = _run_gate(
        PATH=os.environ["PATH"], PLAN="success", COUNT="1",
        COUNT_0="1", COUNT_1="1", COUNT_2="1", COUNT_3="1", COUNT_4="1", COUNT_5="1",
        SHARD_0="success", SHARD_1="success", SHARD_2="success",
        SHARD_3="success", SHARD_4="success", SHARD_5="failure",
        MATRIX_0=m0, MATRIX_1=m1, MATRIX_2=m2,
        MATRIX_3=m3, MATRIX_4=m4, MATRIX_5=m5,
    )
    assert proc.returncode != 0, (
        "gate passed with a failed final continuation — a green run whose "
        "chain extension silently died\n" + proc.stdout
    )


def test_the_gate_forgives_a_shard_a_later_continuation_carried():
    """tunaos-packages#684. Run 33840428161: build-0 failed on a transient
    upstream fetch, build-1 resumed its partial and built through it,
    build-2 finished. The chain completed; the gate used to call it red."""
    m0, m1, m2, m3, m4, m5 = _chain("gnome50-el10-x86_64")
    proc = _run_gate(
        PATH=os.environ["PATH"], PLAN="success", COUNT="1",
        COUNT_0="1", COUNT_1="1", COUNT_2="1",
        SHARD_0="failure", SHARD_1="success", SHARD_2="success",
        SHARD_3="skipped", SHARD_4="skipped", SHARD_5="skipped",
        MATRIX_0=m0, MATRIX_1=m1, MATRIX_2=m2,
        MATRIX_3=m3, MATRIX_4=m4, MATRIX_5=m5,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_gate_ignores_empty_shards():
    proc = _run_gate(
        PATH=os.environ["PATH"], PLAN="success", COUNT="2",
        COUNT_0="2", COUNT_1="0", COUNT_2="0",
        SHARD_0="success", SHARD_1="skipped", SHARD_2="skipped",
        MATRIX_0=json.dumps({"include": [{"id": "a"}, {"id": "b"}]}),
        MATRIX_1='{"include":[]}', MATRIX_2='{"include":[]}',
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_a_deferred_build_still_uploads_its_partial():
    """The linchpin. A deferred chain exits 0, so its outcome is `success` —
    which the partial upload's allowlist (failure/cancelled) did not cover.
    Without this clause a deferred shard uploads nothing, the next shard
    restores the previous DAY's partial, and the continuation design loses
    exactly the hours it exists to bank. Caught by reading the seam before
    the first live run, the same class as SOURCE_DATE_EPOCH in #464: the
    units were right and the seam was wrong."""
    steps = yaml.safe_load(CELL.read_text())["jobs"]["build"]["steps"]
    partial = next(s for s in steps
                   if "-partial" in str((s.get("with") or {}).get("name", "")))
    cond = partial.get("if", "")
    assert "chain_deferred" in cond, (
        "the partial upload ignores deferral; continuation shards will "
        "resume stale work"
    )
    # Still an allowlist: a cache-hit (outcome `skipped`) must not upload —
    # that regression cost a redundant ~500MB copy per green cell once.
    assert "outcome == 'failure'" in cond and "!=" not in cond


def test_the_overwrite_has_the_permission_it_needs():
    """upload-artifact implements overwrite by DELETING the existing artifact
    first, and the delete API requires `actions: write`. Both the cell
    workflow and its caller declared `actions: read` — the second shard's
    partial upload would have 403'd at exactly the hand-off the whole design
    depends on, at runtime, tonight. A called workflow cannot request more
    than its caller grants, so BOTH files must say write."""
    grants = [yaml.safe_load(CELL.read_text()).get("permissions", {})]
    # The caller grants per job: every job that calls the cell needs write.
    grants += [job.get("permissions", {})
               for job in yaml.safe_load(FACTORY.read_text())["jobs"].values()
               if "package-factory-cell.yml" in str(job.get("uses", ""))]
    assert len(grants) > 1, "no job calls the cell workflow"
    for perms in grants:
        assert perms.get("actions") == "write", (
            f"actions permission is {perms.get('actions')!r}; "
            "the shared-partial overwrite will be rejected"
        )


def test_pull_requests_do_not_continue_alma10_cells():
    """Off main an alma10 continuation has no resume: it would rebuild the chain
    from tier 0. Other families keep theirs, and the nightly (which never passes
    the flag) keeps every one."""
    cells = {c["id"]: c for c in plan_args()[0] if c["engine"] == "build-chain"}
    alma = [i for i, c in cells.items() if str(c.get("mock_config", "")).startswith("alma10-")]
    assert alma, "no alma10 cell in the nightly plan: the fixture moved"
    nightly = plan_args()
    on_pr = plan_args("--no-unresumable-continuations")
    for index, suffix in ((1, "-c1"), (2, "-c2")):
        nightly_ids = {c["id"] for c in nightly[index]}
        pr_ids = {c["id"] for c in on_pr[index]}
        for cell_id in alma:
            assert f"{cell_id}{suffix}" in nightly_ids
            assert f"{cell_id}{suffix}" not in pr_ids
        others = [i for i, c in cells.items() if i not in alma and not c.get("tiers") and not c.get("canary")]
        assert others
        assert all(f"{i}{suffix}" in pr_ids for i in others), "non-alma continuations must survive"
