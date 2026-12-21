"""The #1037 two-level install gate.

Option A, decided on the issue: a job that holds a secret other than
GITHUB_TOKEN, or any write permission, installs PyPI/npm code only from a
file with hashes (`pip install --require-hashes -r ...`, `npm ci`). Every
other job names an exact version, which Renovate can bump. The gate runs
report-only first; the first test makes this repository required at once
because every site is fixed in the same change.
"""
from __future__ import annotations

import importlib.util
import pathlib
import textwrap

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-job-installs.py"
spec = importlib.util.spec_from_file_location("check_job_installs", SCRIPT)
check_job_installs = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(check_job_installs)


def run(tmp_path, body: str, name: str = "workflow.yml"):
    (tmp_path / name).write_text(textwrap.dedent(body), encoding="utf-8")
    return check_job_installs.check(tmp_path, tmp_path).items


def requirements(tmp_path, name: str, body: str) -> str:
    (tmp_path / name).write_text(textwrap.dedent(body), encoding="utf-8")
    return name


HASHED = """\
    pyyaml==6.0.4 \\
        --hash=sha256:{} \\
""".format("ab" * 32)


def test_the_repository_meets_the_rule():
    """The required check: this repository has no unlevelled install."""
    findings = check_job_installs.check(ROOT / ".github" / "workflows")
    assert findings.items == [], "\n".join(findings.items)


def test_a_level_two_job_may_name_an_exact_version(tmp_path):
    assert run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: pip install pyyaml==6.0.4
        """) == []


def test_a_level_two_job_may_not_float(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: pip install pyyaml
        """)
    assert len(findings) == 1
    assert "no exact version" in findings[0]


def test_a_level_one_job_needs_hashes(tmp_path):
    requirements(tmp_path, "requirements.txt", "pyyaml==6.0.4\n")
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          publish:
            runs-on: ubuntu-latest
            permissions: {packages: write}
            steps:
              - run: pip install -r requirements.txt
        """)
    assert len(findings) == 1
    assert "without --require-hashes" in findings[0]


def test_require_hashes_alone_is_not_enough(tmp_path):
    """A version with no hash is level 2; a credential needs level 1."""
    requirements(tmp_path, "requirements.txt", "pyyaml==6.0.4\n")
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          publish:
            runs-on: ubuntu-latest
            permissions: {packages: write}
            steps:
              - run: pip install --require-hashes -r requirements.txt
        """)
    assert len(findings) == 1
    assert "has no SHA-256 for every requirement" in findings[0]


def test_a_hashed_requirements_file_passes_level_one(tmp_path):
    requirements(tmp_path, "requirements.txt", HASHED)
    assert run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          publish:
            runs-on: ubuntu-latest
            permissions: {packages: write}
            steps:
              - run: pip install --require-hashes -r requirements.txt
        """) == []


def test_a_secret_makes_a_job_level_one(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          publish:
            runs-on: ubuntu-latest
            steps:
              - run: python3 -m pip install pyyaml==6.0.4
                env:
                  TOKEN: ${{ secrets.PUBLISH_TOKEN }}
        """)
    assert len(findings) == 1
    assert "credential" in findings[0]


def test_github_token_does_not_make_a_job_level_one(tmp_path):
    assert run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - run: pip install pyyaml==6.0.4
                env:
                  GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        """) == []


def test_write_all_is_level_one(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        jobs:
          publish:
            permissions: write-all
            runs-on: ubuntu-latest
            steps:
              - run: pip install pyyaml==6.0.4
        """)
    assert len(findings) == 1


def test_npm_ci_needs_a_lockfile(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: npm ci
        """)
    assert len(findings) == 1
    assert "npm ci in . has no committed lockfile" in findings[0]


def test_npm_install_in_a_credential_job_is_reported(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          deploy:
            runs-on: ubuntu-latest
            permissions: {contents: write}
            steps:
              - run: npm install -g wrangler@4
        """)
    assert len(findings) == 1
    assert "npm install" in findings[0]


def test_npm_install_of_an_exact_version_is_level_two(tmp_path):
    assert run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: npm install -g wrangler@4.0.0
        """) == []


def test_npx_needs_an_exact_version(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: npx cowsay hello
        """)
    assert len(findings) == 1
    assert "newest upload" in findings[0]


def test_an_unknown_pip_option_is_not_silently_accepted(tmp_path):
    findings = run(tmp_path, """
        name: t
        on: push
        permissions: {contents: read}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - run: pip install --require-hashes -r missing.txt
        """)
    assert len(findings) == 1
    assert "missing" in findings[0]


def test_the_requirements_file_mode_reads_continuations(tmp_path):
    hashed = tmp_path / "hashed.txt"
    hashed.write_text(textwrap.dedent("""\
        pyyaml==6.0.4 \\
            --hash=sha256:{} \\
        zstandard==0.26.0 \\
            --hash=sha256:{}
        """).format("ab" * 32, "cd" * 32), encoding="utf-8")
    assert check_job_installs.requirements_mode(hashed) == "hashed"
    pinned = tmp_path / "pinned.txt"
    pinned.write_text("pyyaml==6.0.4\nzstandard==0.26.0\n", encoding="utf-8")
    assert check_job_installs.requirements_mode(pinned) == "pinned"
    ranged = tmp_path / "ranged.txt"
    ranged.write_text("pyyaml>=6.0.4\n", encoding="utf-8")
    assert check_job_installs.requirements_mode(ranged) == "unpinned"
    mixed = tmp_path / "mixed.txt"
    mixed.write_text("pyyaml==6.0.4 \\\n    --hash=sha256:%s\nzstandard==0.26.0\n" % ("ab" * 32),
                     encoding="utf-8")
    assert check_job_installs.requirements_mode(mixed) == "pinned"