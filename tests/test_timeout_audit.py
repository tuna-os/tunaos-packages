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
    (workflows / "sample.yaml").write_text("jobs:\n  yaml-uncapped:\n    runs-on: ubuntu-latest\n")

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


def _run(tmp_path, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _write_workflow(tmp_path, body, name="sample.yml"):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    (workflows / name).write_text(body)


def _reported_lines(result):
    return [line.strip() for line in result.stdout.splitlines() if "::" in line]


def test_max_enforces_numeric_caps(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  within-default:\n"
        "    timeout-minutes: 60\n"
        "  within-float:\n"
        "    timeout-minutes: 60.0\n"
        "  within-string:\n"
        '    timeout-minutes: "60"\n'
        "  oversized:\n"
        "    timeout-minutes: 61\n"
        "  float-oversized:\n"
        "    timeout-minutes: 400.0\n"
        "  str-oversized:\n"
        '    timeout-minutes: "400"\n'
        "  str-float-oversized:\n"
        '    timeout-minutes: "400.5"\n',
    )
    prefix = ".github/workflows/sample.yml::"

    report_only = _run(tmp_path)
    assert report_only.returncode == 0
    assert _reported_lines(report_only) == [
        f"{prefix}oversized (61)",
        f"{prefix}float-oversized (400.0)",
        f"{prefix}str-oversized (400)",
        f"{prefix}str-float-oversized (400.5)",
    ]

    assert _run(tmp_path, "--check").returncode == 1

    failed_360 = _run(tmp_path, "--max", "360", "--check")
    assert failed_360.returncode == 1
    assert _reported_lines(failed_360) == [
        f"{prefix}float-oversized (400.0)",
        f"{prefix}str-oversized (400)",
        f"{prefix}str-float-oversized (400.5)",
    ]
    assert f"{prefix}oversized (61)" not in failed_360.stdout

    assert _run(tmp_path, "--max", "401", "--check").returncode == 0


def test_expression_literals_are_checked_against_max(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  branchy:\n"
        "    timeout-minutes: ${{ inputs.fast && 30 || 90 }}\n"
        "  within:\n"
        "    timeout-minutes: ${{ inputs.fast && 30 || 45 }}\n"
        "  digits-in-names:\n"
        "    timeout-minutes: ${{ matrix.ubuntu-24 && 30 || 45 }}\n",
    )
    prefix = ".github/workflows/sample.yml::"

    failed = _run(tmp_path, "--max", "60", "--check")
    assert failed.returncode == 1
    assert _reported_lines(failed) == [f"{prefix}branchy (${{{{ inputs.fast && 30 || 90 }}}})"]
    assert _run(tmp_path, "--max", "90", "--check").returncode == 0


def test_unbounded_and_malformed_expression_literals_are_invalid(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  no-literals:\n"
        "    timeout-minutes: ${{ fromJSON(inputs.minutes) }}\n"
        "  var-or-literal:\n"
        "    timeout-minutes: ${{ matrix.timeout || 60 }}\n"
        "  call-or-literal:\n"
        "    timeout-minutes: ${{ fromJSON(inputs.minutes) || 10 }}\n"
        "  neg-literal:\n"
        "    timeout-minutes: ${{ inputs.fast && -5 || 30 }}\n"
        "  neg-spaced:\n"
        "    timeout-minutes: ${{ inputs.fast && - 10 || 30 }}\n"
        "  hex-literal:\n"
        "    timeout-minutes: ${{ 0x1F4 }}\n"
        "  sci-literal:\n"
        "    timeout-minutes: ${{ 1e3 }}\n"
        "  identifier-hyphen:\n"
        "    timeout-minutes: ${{ matrix.ubuntu-24 && 30 || 45 }}\n"
        "  quoted-literals:\n"
        "    timeout-minutes: ${{ inputs.env != '0x1F4-5e2' && 30 || 45 }}\n",
    )
    prefix = ".github/workflows/sample.yml::"

    failed = _run(tmp_path, "--check")
    assert failed.returncode == 1
    assert _reported_lines(failed) == [
        f"{prefix}no-literals ('${{{{ fromJSON(inputs.minutes) }}}}')",
        f"{prefix}var-or-literal ('${{{{ matrix.timeout || 60 }}}}')",
        f"{prefix}call-or-literal ('${{{{ fromJSON(inputs.minutes) || 10 }}}}')",
        f"{prefix}neg-literal ('${{{{ inputs.fast && -5 || 30 }}}}')",
        f"{prefix}neg-spaced ('${{{{ inputs.fast && - 10 || 30 }}}}')",
        f"{prefix}hex-literal ('${{{{ 0x1F4 }}}}')",
        f"{prefix}sci-literal ('${{{{ 1e3 }}}}')",
    ]


def test_expression_non_literal_branches_and_interpolation_are_invalid(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  var-in-and:\n"
        "    timeout-minutes: ${{ inputs.fast && matrix.timeout || 60 }}\n"
        "  var-in-or-fallback:\n"
        "    timeout-minutes: ${{ inputs.fast && 60 || matrix.timeout }}\n"
        "  unguarded-and:\n"
        "    timeout-minutes: ${{ inputs.fast && 60 }}\n"
        "  missing-final-fallback:\n"
        "    timeout-minutes: ${{ inputs.a && 30 || inputs.b && 45 }}\n"
        "  string-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && 30 || '60' }}\n"
        "  string-and-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && '30' || 60 }}\n"
        "  bool-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && 30 || true }}\n"
        "  null-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && 30 || null }}\n"
        "  zero-and-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && 0 || 60 }}\n"
        "  zero-or-branch:\n"
        "    timeout-minutes: ${{ inputs.fast && 60 || 0 }}\n"
        "  or-precedence-leak:\n"
        "    timeout-minutes: ${{ inputs.a == 'x' || inputs.b && 30 || 60 }}\n"
        "  literal-or-var:\n"
        "    timeout-minutes: ${{ 60 || matrix.timeout }}\n"
        "  trailing-text:\n"
        "    timeout-minutes: ${{ 30 }}0\n"
        "  leading-text:\n"
        "    timeout-minutes: 1${{ 30 }}\n"
        "  multiple-exprs:\n"
        "    timeout-minutes: ${{ 30 }}${{ 60 }}\n"
        "  unclosed-expr:\n"
        "    timeout-minutes: ${{ 30 }\n"
        "  valid-chained:\n"
        "    timeout-minutes: ${{ inputs.a && 30 || inputs.b && 45 || 60 }}\n"
        "  valid-grouped-cond:\n"
        "    timeout-minutes: ${{ (inputs.a == 'x' || inputs.b) && 30 || 45 }}\n"
        "  valid-cmp-zero:\n"
        "    timeout-minutes: ${{ matrix.shards > 0 && 30 || 45 }}\n"
        "  valid-quoted-braces:\n"
        "    timeout-minutes: ${{ inputs.x == '}}' && 30 || 45 }}\n"
        "  valid-not-cond:\n"
        "    timeout-minutes: ${{ !inputs.slow && 30 || 60 }}\n"
        "  valid-call-cond:\n"
        "    timeout-minutes: ${{ contains(inputs.tags, 'fast') && 30 || 45 }}\n",
    )
    prefix = ".github/workflows/sample.yml::"

    failed = _run(tmp_path, "--check")
    assert failed.returncode == 1
    assert _reported_lines(failed) == [
        f"{prefix}var-in-and ('${{{{ inputs.fast && matrix.timeout || 60 }}}}')",
        f"{prefix}var-in-or-fallback ('${{{{ inputs.fast && 60 || matrix.timeout }}}}')",
        f"{prefix}unguarded-and ('${{{{ inputs.fast && 60 }}}}')",
        f"{prefix}missing-final-fallback ('${{{{ inputs.a && 30 || inputs.b && 45 }}}}')",
        f"{prefix}string-branch (\"${{{{ inputs.fast && 30 || '60' }}}}\")",
        f"{prefix}string-and-branch (\"${{{{ inputs.fast && '30' || 60 }}}}\")",
        f"{prefix}bool-branch ('${{{{ inputs.fast && 30 || true }}}}')",
        f"{prefix}null-branch ('${{{{ inputs.fast && 30 || null }}}}')",
        f"{prefix}zero-and-branch ('${{{{ inputs.fast && 0 || 60 }}}}')",
        f"{prefix}zero-or-branch ('${{{{ inputs.fast && 60 || 0 }}}}')",
        f"{prefix}or-precedence-leak (\"${{{{ inputs.a == 'x' || inputs.b && 30 || 60 }}}}\")",
        f"{prefix}literal-or-var ('${{{{ 60 || matrix.timeout }}}}')",
        f"{prefix}trailing-text ('${{{{ 30 }}}}0')",
        f"{prefix}leading-text ('1${{{{ 30 }}}}')",
        f"{prefix}multiple-exprs ('${{{{ 30 }}}}${{{{ 60 }}}}')",
        f"{prefix}unclosed-expr ('${{{{ 30 }}')",
    ]

    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  chained-oversized:\n"
        "    timeout-minutes: ${{ inputs.a && 30 || inputs.b && 45 || 70 }}\n"
        "  nested-oversized:\n"
        "    timeout-minutes: ${{ inputs.a && (inputs.b && 30 || 90) || 45 }}\n"
        "  cmp-zero-oversized:\n"
        "    timeout-minutes: ${{ matrix.shards > 0 && 30 || 90 }}\n",
        name="oversized.yml",
    )
    oversized = _run(tmp_path, "--check")
    assert oversized.returncode == 1
    assert (
        ".github/workflows/oversized.yml::chained-oversized (${{ inputs.a && 30 || inputs.b && 45 || 70 }})"
        in oversized.stdout
    )
    assert (
        ".github/workflows/oversized.yml::nested-oversized (${{ inputs.a && (inputs.b && 30 || 90) || 45 }})"
        in oversized.stdout
    )
    assert (
        ".github/workflows/oversized.yml::cmp-zero-oversized (${{ matrix.shards > 0 && 30 || 90 }})"
        in oversized.stdout
    )


def test_justified_ceiling_allows_listed_job_only(tmp_path):
    body = "jobs:\n  build:\n    timeout-minutes: ${{ inputs.r != 'x' && 360 || 660 }}\n"
    _write_workflow(tmp_path, body, "publish-build-chain-rpms.yml")
    assert _run(tmp_path, "--max", "360", "--check").returncode == 0

    _write_workflow(tmp_path, body, "other.yml")
    failed = _run(tmp_path, "--max", "360", "--check")
    assert failed.returncode == 1
    assert _reported_lines(failed) == [
        ".github/workflows/other.yml::build (${{ inputs.r != 'x' && 360 || 660 }})"
    ]


def test_justified_ceiling_does_not_allow_more_than_listed(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n  build:\n    timeout-minutes: 700\n",
        "publish-build-chain-rpms.yml",
    )
    failed = _run(tmp_path, "--max", "360", "--check")
    assert failed.returncode == 1
    assert "publish-build-chain-rpms.yml::build (700)" in failed.stdout


def test_max_rejects_non_numeric_string_without_expression(tmp_path):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "sample.yml").write_text(
        "jobs:\n"
        "  non-numeric:\n"
        '    timeout-minutes: "unlimited"\n'
        "  empty-str:\n"
        '    timeout-minutes: ""\n'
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


def test_booleans_zero_and_negative_timeouts_are_invalid(tmp_path):
    _write_workflow(
        tmp_path,
        "jobs:\n"
        "  bool-true:\n"
        "    timeout-minutes: true\n"
        "  bool-false:\n"
        "    timeout-minutes: false\n"
        "  zero:\n"
        "    timeout-minutes: 0\n"
        "  negative:\n"
        "    timeout-minutes: -5\n"
        "  negative-str:\n"
        '    timeout-minutes: "-5"\n'
        "  infinite:\n"
        "    timeout-minutes: .inf\n"
        "  ok:\n"
        "    timeout-minutes: 5\n",
    )
    prefix = ".github/workflows/sample.yml::"
    expected = [
        f"{prefix}bool-true (True)",
        f"{prefix}bool-false (False)",
        f"{prefix}zero (0)",
        f"{prefix}negative (-5)",
        f"{prefix}negative-str ('-5')",
        f"{prefix}infinite (inf)",
    ]

    failed = _run(tmp_path, "--max", "360", "--check")
    assert failed.returncode == 1
    assert _reported_lines(failed) == expected
    assert _run(tmp_path, "--max", "360").returncode == 0


def test_all_non_reusable_jobs_pass_default_timeout_audit():
    assert timeout_audit.find_jobs_without_timeouts(ROOT) == []
    assert len(timeout_audit.JUSTIFIED_CEILINGS) == 20

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(ROOT), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_justified_ceilings_are_not_stale():
    for key, ceiling in timeout_audit.JUSTIFIED_CEILINGS.items():
        path, job_name = key.split("::")
        assert (ROOT / path).is_file(), key
        jobs = yaml.safe_load((ROOT / path).read_text())["jobs"]
        assert job_name in jobs, key
        assert "timeout-minutes" in jobs[job_name], key
        values = timeout_audit._timeout_values(jobs[job_name]["timeout-minutes"])
        assert values and max(values) == ceiling, key
        assert ceiling > 60, key


def test_ruled_caps_on_previously_uncapped_jobs():
    expected = {
        "build-mock-runner.yml": {"build-and-push": 10, "build-and-push-aarch64": 10},
        "publish-tideforge-debs.yml": {"build": 30},
        "tideforge-portable-experiment.yml": {
            "native-package": 25,
            "native-baseline": 30,
            "benchmark": 5,
        },
        "build.yml": {"build": 60},
    }
    for filename, caps in expected.items():
        workflow = yaml.safe_load((ROOT / ".github" / "workflows" / filename).read_text())
        for job, cap in caps.items():
            assert workflow["jobs"][job]["timeout-minutes"] == cap, (filename, job)


def test_build_distributed_tier_jobs_have_provisional_60_minute_cap():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "build-distributed.yml").read_text()
    )
    build_jobs = {name: job for name, job in workflow["jobs"].items() if name.startswith("build-")}
    assert len(build_jobs) == 17
    assert {job["timeout-minutes"] for job in build_jobs.values()} == {60}


def test_justified_ceilings_have_no_stale_entries():
    for key, ceiling in timeout_audit.JUSTIFIED_CEILINGS.items():
        workflow_path, job_name = key.split("::")
        path = ROOT / workflow_path
        assert path.is_file(), f"{key}: workflow file does not exist"
        jobs = yaml.safe_load(path.read_text())["jobs"]
        assert job_name in jobs, f"{key}: job does not exist"
        assert "timeout-minutes" in jobs[job_name], f"{key}: job has no timeout-minutes"
        values = timeout_audit._timeout_values(jobs[job_name]["timeout-minutes"])
        assert values is not None, f"{key}: timeout-minutes is not a verifiable cap"
        assert max(values) == ceiling, f"{key}: listed ceiling differs from the job's cap"
        assert ceiling > 60, f"{key}: ceiling within the default cap needs no entry"


def test_ci_timeout_audit_enforces_default_max():
    expected_cmd = "python3 scripts/timeout-audit.py --dir . --check"

    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "actions-security.yml").read_text())
    audit_job = workflow["jobs"]["timeout-audit"]
    assert audit_job["timeout-minutes"] == 60
    command = next(
        step["run"] for step in audit_job["steps"] if "timeout-audit.py" in step.get("run", "")
    )
    assert command == expected_cmd

    tekton = yaml.safe_load((ROOT / ".tekton" / "actions-security.yaml").read_text())
    scripts_task = next(
        task for task in tekton["spec"]["pipelineSpec"]["tasks"] if task["name"] == "scripts"
    )
    script_body = scripts_task["taskSpec"]["steps"][0]["script"]
    assert expected_cmd in script_body
    assert "--max 360" not in script_body
