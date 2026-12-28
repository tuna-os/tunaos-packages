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


def test_max_enforces_numeric_caps_and_exempts_expressions(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    workflow = workflows / "sample.yml"
    workflow.write_text(
        "jobs:\n"
        "  within-default:\n"
        "    timeout-minutes: 60\n"
        "  within-float:\n"
        "    timeout-minutes: 60.0\n"
        "  within-string:\n"
        "    timeout-minutes: \"60\"\n"
        "  oversized:\n"
        "    timeout-minutes: 61\n"
        "  float-oversized:\n"
        "    timeout-minutes: 400.0\n"
        "  str-oversized:\n"
        "    timeout-minutes: \"400\"\n"
        "  str-float-oversized:\n"
        "    timeout-minutes: \"400.5\"\n"
        "  expression:\n"
        "    timeout-minutes: \"${{ inputs.runner != 'runs-on' && 360 || 660 }}\"\n"
    )

    report_only = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert report_only.returncode == 0
    for name in ("oversized", "float-oversized", "str-oversized", "str-float-oversized"):
        assert f".github/workflows/sample.yml::{name}" in report_only.stdout
    for name in ("within-default", "within-float", "within-string", "expression"):
        assert name not in report_only.stdout

    failed_default = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed_default.returncode == 1
    for name in ("oversized", "float-oversized", "str-oversized", "str-float-oversized"):
        assert f".github/workflows/sample.yml::{name}" in failed_default.stdout
    for name in ("within-default", "within-float", "within-string", "expression"):
        assert name not in failed_default.stdout

    failed_360 = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--max", "360", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed_360.returncode == 1
    for name in ("float-oversized", "str-oversized", "str-float-oversized"):
        assert f".github/workflows/sample.yml::{name}" in failed_360.stdout
    assert "oversized\n" not in failed_360.stdout
    assert "::oversized " not in failed_360.stdout
    assert "expression" not in failed_360.stdout

    passed_raised = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--max", "401", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert passed_raised.returncode == 0


def test_max_rejects_non_numeric_string_without_expression(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "sample.yml").write_text(
        "jobs:\n"
        "  non-numeric:\n"
        "    timeout-minutes: \"unlimited\"\n"
        "  empty-str:\n"
        "    timeout-minutes: \"\"\n"
    )

    report_only = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--max", "360"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert report_only.returncode == 0
    assert ".github/workflows/sample.yml::non-numeric" in report_only.stdout
    assert ".github/workflows/sample.yml::empty-str" in report_only.stdout

    failed = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--max", "360", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode == 1
    assert ".github/workflows/sample.yml::non-numeric" in failed.stdout
    assert ".github/workflows/sample.yml::empty-str" in failed.stdout


def test_max_ignores_boolean_timeout_minutes(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "sample.yml").write_text(
        "jobs:\n"
        "  bool-val:\n"
        "    timeout-minutes: true\n"
    )

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), "--max", "0", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0


def test_all_non_reusable_jobs_are_capped_within_360_minutes():
    assert timeout_audit.find_jobs_without_timeouts(ROOT) == []

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(ROOT), "--max", "360", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_ci_timeout_audit_enforces_max_360():
    expected_cmd = "python3 scripts/timeout-audit.py --dir . --max 360 --check"

    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "actions-security.yml").read_text()
    )
    audit_job = workflow["jobs"]["timeout-audit"]
    assert audit_job["timeout-minutes"] == 60
    command = next(step["run"] for step in audit_job["steps"]
                   if "timeout-audit.py" in step.get("run", ""))
    assert command == expected_cmd

    tekton = yaml.safe_load((ROOT / ".tekton" / "actions-security.yaml").read_text())
    scripts_task = next(
        task for task in tekton["spec"]["pipelineSpec"]["tasks"]
        if task["name"] == "scripts"
    )
    script_body = scripts_task["taskSpec"]["steps"][0]["script"]
    assert expected_cmd in script_body
