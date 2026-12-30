"""Scheduled workflow cadence and no-skip contract."""

from __future__ import annotations

import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow_document(name: str) -> dict:
    return yaml.safe_load(
        (WORKFLOWS / name).read_text(encoding="utf-8")
    ) or {}


def events(document: dict) -> dict:
    return document.get("on") or document.get(True) or {}


def test_scheduled_workflows_use_the_staggered_cadence():
    expected = {
        "bump-stable-package-sources.yml": ["23 9 * * 1"],
        "pages.yml": ["17 10 * * *"],
        "reproducibility-verifier.yml": ["0 11 * * 1"],
        "hummingbird-installability.yml": ["15 12 * * *"],
        "upstream-drift.yml": ["25 */6 * * *"],
        "upstream-shadowing.yml": ["45 14 * * *"],
    }

    for name, crons in expected.items():
        assert [item["cron"] for item in events(workflow_document(name))["schedule"]] == crons


def test_scheduled_workflows_do_not_share_minute_hour_slots():
    slots: dict[tuple[int, int], str] = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        schedule = events(workflow_document(path.name)).get("schedule") or []
        for item in schedule:
            minute, hour, *_ = item["cron"].split()
            minutes = range(60) if minute == "*" else [int(minute)]
            if hour == "*":
                hours = range(24)
            elif hour.startswith("*/"):
                step = int(hour.removeprefix("*/"))
                hours = range(0, 24, step)
            else:
                hours = [int(hour)]
            for scheduled_minute in minutes:
                for scheduled_hour in hours:
                    slot = (scheduled_minute, scheduled_hour)
                    previous = slots.get(slot)
                    assert previous is None or previous == path.name, (
                        f"{path.name} shares {scheduled_minute:02d}:"
                        f"{scheduled_hour:02d} UTC with {previous}"
                    )
                    slots[slot] = path.name


def test_bump_schedule_runs_are_serialized_without_cancelling():
    document = workflow_document("bump-stable-package-sources.yml")
    assert document.get("concurrency") == {
        "group": "${{ github.workflow }}-${{ github.ref }}",
        "cancel-in-progress": False,
    }


def test_the_shadowing_schedule_only_reports():
    document = workflow_document("upstream-shadowing.yml")
    assert set(events(document)) == {"schedule", "workflow_dispatch"}
    assert document["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in document["jobs"].values())
    steps = [s for job in document["jobs"].values() for s in job["steps"]]
    check = next(s["run"] for s in steps
                 if "check-upstream-shadowing.py" in s.get("run", ""))
    assert "--warn-only" in check
    assert "--report-json" in check
    assert '--summary "$GITHUB_STEP_SUMMARY"' in check
    upload = next(s for s in steps
                  if "upload-artifact" in s.get("uses", ""))
    assert upload["if"] == "always()"


def test_every_workflow_action_is_in_the_actions_lock():
    # zizmor treats a `uses:` with no lock entry as unpinned.
    locked = yaml.safe_load(
        (WORKFLOWS / "actions.lock").read_text(encoding="utf-8")
    )["workflows"]
    missing = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job in workflow_document(path.name)["jobs"].values():
            for item in (job, *job.get("steps", [])):
                uses = item.get("uses", "")
                if not uses or uses.startswith(("./", "$/", "docker://")):
                    continue
                # The lock names the repository, not a subpath inside it.
                action, ref = uses.split("@", 1)
                entry = "/".join(action.split("/")[:2]) + "@" + ref
                if entry not in locked.get(f".github/workflows/{path.name}", []):
                    missing.append(f"{path.name}: {uses}")
    assert not missing


def test_external_state_schedules_do_not_use_a_sha_schedule_gate():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "reusable-schedule-gate.yml" not in text, (
            f"{path.name} must not skip external-state or full scheduled work"
        )

    # These event paths already existed and must remain unconditional on a
    # prior run of the same commit.
    expected_events = {
        "bump-stable-package-sources.yml": {"workflow_dispatch"},
        "pages.yml": {"push", "pull_request", "workflow_dispatch"},
        "reproducibility-verifier.yml": {"pull_request", "workflow_dispatch"},
        "hummingbird-installability.yml": {
            "pull_request",
            "workflow_dispatch",
        },
    }
    for name, required in expected_events.items():
        assert required <= events(workflow_document(name)).keys()
