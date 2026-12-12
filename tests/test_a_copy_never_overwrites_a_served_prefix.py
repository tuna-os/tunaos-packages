"""A copy from R2 never replaces a GHCR artifact that the site already serves.

Once workers/wrangler.toml routes a prefix, its artifact is the live repository
and the publishers write to it. mirror-r2-prefix-to-ghcr.yml copies the R2
tree over that same artifact name, so a late copy would roll the repository
back to the older R2 state. The copy step refuses a routed prefix.

Falsification: delete the "Refuse to copy" step and
test_a_routed_prefix_is_refused fails because the step is not found; make the
step print nothing and the same test sees exit 0.
"""
import json
import os
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/mirror-r2-prefix-to-ghcr.yml"


def refuse_step():
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["mirror"]["steps"]
    names = [s.get("name", "") for s in steps]
    step = next(s for s in steps if s.get("name", "").startswith("Refuse to copy"))
    assert names.index(step["name"]) < names.index("Copy the prefix down from R2")
    return step


def run(tmp_path, name, routes):
    (tmp_path / "workers").mkdir()
    (tmp_path / "workers/wrangler.toml").write_text(
        f"[vars]\nGHCR_ROUTES = '''{json.dumps(routes)}'''\n")
    env = {**os.environ, "NAME": name, "GITHUB_REPOSITORY_OWNER": "Tuna-OS"}
    return subprocess.run(["bash", "-c", refuse_step()["run"]], cwd=tmp_path, env=env,
                          capture_output=True, text=True)


def test_a_routed_prefix_is_refused(tmp_path):
    result = run(tmp_path, "gnome49-10-stream-x86_64",
                 {"gnome49/10-stream-x86_64/": "tuna-os/tunaos-repo/gnome49-10-stream-x86_64:current"})
    assert result.returncode == 1
    assert "gnome49/10-stream-x86_64/" in result.stdout


def test_an_unrouted_prefix_is_copied(tmp_path):
    result = run(tmp_path, "gnome50-10-stream-x86_64",
                 {"gnome49/10-stream-x86_64/": "tuna-os/tunaos-repo/gnome49-10-stream-x86_64:current"})
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_deployed_route_would_be_refused(tmp_path):
    deployed = json.loads(tomllib.loads((ROOT / "workers/wrangler.toml").read_text())["vars"]["GHCR_ROUTES"])
    if not deployed:
        pytest.skip("no prefix is routed yet")
    for prefix in deployed:
        name = prefix.rstrip("/").lower().replace("/", "-")
        if deployed[prefix].rsplit(":", 1)[0] != f"tuna-os/tunaos-repo/{name}":
            continue
        case = tmp_path / name
        case.mkdir()
        assert run(case, name, deployed).returncode == 1
