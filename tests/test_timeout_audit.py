import importlib.util
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "timeout-audit.py"
SPEC = importlib.util.spec_from_file_location("timeout_audit", SCRIPT)
timeout_audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(timeout_audit)

EXPECTED_UNCAPPED = {
    *(f".github/workflows/build-distributed.yml::{name}" for name in (
        "build-base-tools",
        "build-build-tools",
        "build-glib2-bootstrap",
        "build-bootstrap-libs",
        "build-cairo-layer",
        "build-gi-bootstrap",
        "build-glib2-full",
        "build-gi-full",
        "build-core-libraries",
        "build-system-tools",
        "build-gtk-core",
        "build-desktop-foundations",
        "build-parental-controls",
        "build-shell-foundations",
        "build-gnome-shell",
        "build-session-layer",
        "build-post-session",
    )),
    ".github/workflows/build-mock-runner.yml::build-and-push",
    ".github/workflows/build-mock-runner.yml::build-and-push-aarch64",
    ".github/workflows/build.yml::build",
    ".github/workflows/publish-tideforge-debs.yml::build",
    ".github/workflows/tideforge-portable-experiment.yml::native-package",
    ".github/workflows/tideforge-portable-experiment.yml::native-baseline",
    ".github/workflows/tideforge-portable-experiment.yml::benchmark",
}


def test_report_only_mode_reports_missing_timeouts_without_failing(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "sample.yml").write_text(
        "jobs:\n"
        "  capped:\n"
        "    timeout-minutes: 60\n"
        "  uncapped:\n"
        "    runs-on: ubuntu-latest\n"
        "  reusable:\n"
        "    uses: ./.github/workflows/reusable.yml\n"
    )
    (workflows / "sample.yaml").write_text(
        "jobs:\n"
        "  yaml-uncapped:\n"
        "    runs-on: ubuntu-latest\n"
    )

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert ".github/workflows/sample.yml::uncapped" in result.stdout
    assert ".github/workflows/sample.yaml::yaml-uncapped" in result.stdout
    assert ".github/workflows/sample.yml::reusable" not in result.stdout


def test_check_mode_fails_until_every_non_reusable_job_has_timeout(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    workflow = workflows / "sample.yml"
    workflow.write_text("jobs:\n  uncapped:\n    runs-on: ubuntu-latest\n")

    failed = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode == 1

    workflow.write_text("jobs:\n  capped:\n    timeout-minutes: 60\n")
    passed = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert passed.returncode == 0


def test_only_documented_long_running_jobs_remain_uncapped():
    actual = {
        f"{path.relative_to(ROOT)}::{job}"
        for path, job in timeout_audit.find_jobs_without_timeouts(ROOT)
    }

    assert actual == EXPECTED_UNCAPPED


def test_ci_timeout_audit_is_report_only():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "actions-security.yml").read_text()
    )
    audit_job = workflow["jobs"]["timeout-audit"]

    assert audit_job["timeout-minutes"] == 60
    command = next(step["run"] for step in audit_job["steps"]
                   if "timeout-audit.py" in step.get("run", ""))
    assert command == "python3 scripts/timeout-audit.py --dir ."
