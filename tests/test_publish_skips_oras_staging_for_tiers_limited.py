"""A tiers-limited publish is a slice: it must not pull the shared ORAS
staging area, or it publishes packages the dispatch did not name (#1252)."""
import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/publish-build-chain-rpms.yml"


def test_oras_staging_pull_is_skipped_when_tiers_is_set():
    text = WORKFLOW.read_text()
    m = re.search(r"^      - name: Pull this cell's RPMs staged in ORAS\n((?:        .*\n)+)", text, re.M)
    assert m, "staging pull step not found"
    assert re.search(r"^        if: \$\{\{ inputs\.tiers == '' && [^|]*\}\}$", m.group(1), re.M)
