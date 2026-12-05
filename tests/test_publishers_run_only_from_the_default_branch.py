"""A job that signs packages, writes the served bucket or deploys the proxy
must run only on the default branch.

`workflow_dispatch` accepts any branch. Without a branch term, a manual run on
an unreviewed branch signs that branch's build with the repository key and
syncs it into the prefix clients install from.
"""

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# What makes a job a publisher: the signing key, a write to the served bucket,
# or the Cloudflare token that deploys the Worker in front of it.
PUBLISHES = re.compile(
    r"secrets\.GPG_PRIVATE_KEY"
    r"|secrets\.CLOUDFLARE_API_TOKEN"
    r"|rclone (sync|copyto|copy|move) \S+ \"?r2:"
    r"|fanout-publish-one\.sh"
)
# Either form the repository already uses: a job `if:` term (lint.yml) or a
# step that fails the job (publish-build-chain-rpms.yml, publish-oras).
ON_DEFAULT_BRANCH = re.compile(
    r"github\.ref == format\('refs/heads/\{0\}', github\.event\.repository\.default_branch\)"
    r"|github\.ref == 'refs/heads/main'"
    r"|test \"\$GITHUB_REF\" = refs/heads/main"
)


def publisher_jobs():
    for path in WORKFLOWS:
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in (workflow.get("jobs") or {}).items():
            if "uses" in job:
                continue  # a caller job: the called workflow's job is checked
            steps = job.get("steps") or []
            body = "\n".join(
                [str(step.get("run", "")) for step in steps]
                + [str(value) for step in steps for value in (step.get("with") or {}).values()]
            )
            if PUBLISHES.search(body):
                yield f"{path.name}:{name}", str(job.get("if", "")) + "\n" + body


def test_the_scan_finds_the_publishers():
    names = {name for name, _ in publisher_jobs()}
    assert "publish-tideforge-rpms.yml:publish" in names
    assert "deploy-worker.yml:deploy" in names


def test_every_publisher_job_requires_the_default_branch():
    unguarded = [n for n, text in publisher_jobs() if not ON_DEFAULT_BRANCH.search(text)]
    assert unguarded == [], (
        f"{len(unguarded)} job(s) sign or publish with no default-branch term: {unguarded}"
    )
