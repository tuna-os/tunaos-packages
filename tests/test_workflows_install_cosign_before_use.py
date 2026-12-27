"""Every job that runs `cosign` must install it in an earlier step."""
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def test_cosign_is_installed_before_it_is_run():
    problems = []
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(wf.read_text())
        for job, spec in (doc.get("jobs") or {}).items():
            installed = False
            for step in spec.get("steps") or []:
                if "sigstore/cosign-installer" in str(step.get("uses", "")):
                    installed = True
                if "cosign" in str(step.get("run", "")) and not installed:
                    problems.append(f"{wf.name}:{job}:{step.get('name')}")
    assert not problems, problems
