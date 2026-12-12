"""Package publishers read and write GHCR only; none of them reaches R2.

Every package folder repo.tunaos.org serves is routed to GHCR by
workers/wrangler.toml's GHCR_ROUTES, so the publishers stopped writing the R2
bucket: .github/scripts/repo-store.sh fails closed on a prefix with no route
instead of falling back to rclone, and no workflow configures an rclone remote,
installs rclone or carries the R2 credentials any more.

deploy-worker.yml is left out: it deploys the Worker with the Cloudflare
account id; it is not a publisher and moves no packages. The Worker itself has
no R2 binding either: every path is served from GHCR or not at all.

Falsification: put an rclone fallback back into repo-store.sh, or an
`[r2]` remote, an R2 secret or `rclone sync ... r2:` into any workflow, or an
r2_buckets binding back into workers/wrangler.toml, and a test here fails.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
STORE = ROOT / ".github" / "scripts" / "repo-store.sh"

NOT_PUBLISHERS = {"deploy-worker.yml"}

# The publishers this change took off R2. Named so a rename cannot quietly
# shrink the scan below.
PUBLISHERS = (
    "build-chain-fanout.yml",
    "build-distributed.yml",
    "build.yml",
    "converge.yml",
    "publish-build-chain-rpms.yml",
    "publish-tideforge-arch.yml",
    "publish-tideforge-debs.yml",
    "publish-tideforge-gentoo.yml",
    "publish-tideforge-rpms.yml",
)

# What "touching R2" looks like in a workflow or script: the rclone tool, the
# `r2:` remote, the bucket and credential variables, and the endpoint.
R2 = re.compile(
    r"rclone"
    r"|\br2:"
    r"|\bR2_(BUCKET|ACCOUNT_ID|ACCESS_KEY_ID|SECRET_ACCESS_KEY|ENDPOINT)\b"
    r"|secrets\.R2_"
    r"|cloudflarestorage\.com"
    r"|CLOUDFLARE_ACCOUNT_ID"
)


def _hits(path: Path) -> list[str]:
    return [f"{path.name}:{n}: {line.strip()}"
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if R2.search(line)]


def _scanned_workflows() -> list[Path]:
    return [p for p in sorted(WORKFLOWS.glob("*.yml")) if p.name not in NOT_PUBLISHERS]


def test_the_named_publishers_are_scanned():
    names = {p.name for p in _scanned_workflows()}
    missing = [name for name in PUBLISHERS if name not in names]
    assert not missing, f"publisher workflows not found (renamed?): {missing}"


@pytest.mark.parametrize("path", _scanned_workflows(), ids=lambda p: p.name)
def test_no_publisher_workflow_references_r2(path):
    hits = _hits(path)
    assert not hits, "a workflow still reaches R2:\n  " + "\n  ".join(hits)


@pytest.mark.parametrize("path", sorted((ROOT / ".github" / "scripts").glob("*.sh")),
                         ids=lambda p: p.name)
def test_no_publisher_script_references_r2(path):
    hits = _hits(path)
    assert not hits, "a publisher script still reaches R2:\n  " + "\n  ".join(hits)


def test_repo_store_has_no_rclone_path():
    text = STORE.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "rclone" not in code
    assert "r2:" not in code
    assert "R2_BUCKET" not in code
    # An unrouted prefix is an error, and not exit 3 ("nothing published
    # yet"), which callers would carry on from with an empty tree.
    assert "is not in GHCR_ROUTES" in code


def test_the_worker_has_no_r2_bucket():
    """repo.tunaos.org serves every path from GHCR or answers 404: no
    r2_buckets binding, and no code path that reads one."""
    import tomllib
    wrangler = tomllib.loads((ROOT / "workers" / "wrangler.toml").read_text(encoding="utf-8"))
    assert "r2_buckets" not in wrangler
    for name, env in wrangler.get("env", {}).items():
        assert "r2_buckets" not in env, f"env.{name} still binds an R2 bucket"
    proxy = (ROOT / "workers" / "repo-proxy.ts").read_text(encoding="utf-8")
    assert "R2_BUCKET" not in proxy
