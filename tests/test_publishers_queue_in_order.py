"""Every holder of the shared publish-rpms lock waits its turn.

By default a concurrency group keeps one pending entry, and a newer one
cancels it: a publish run was dropped that way before any job started (#1117).
`queue: max` keeps them all, but one holder left on the default can still
cancel the entries that are waiting, so every block must carry it.
"""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"

KNOWN_HOLDERS = {
    ("build-chain-fanout.yml", "publish"),
    ("publish-build-chain-rpms.yml", None),
    ("publish-oci-candidate.yml", None),
    ("publish-repo-root-files.yml", None),
    ("publish-tideforge-arch.yml", None),
    ("publish-tideforge-debs.yml", "publish"),
    ("publish-tideforge-gentoo.yml", None),
    ("publish-tideforge-rpms.yml", "publish"),
}


def lock_blocks() -> dict[tuple[str, str | None], object]:
    """(file, job or None for workflow level) -> its publish-rpms block."""
    found = {}
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        scopes = {None: doc, **doc["jobs"]}
        for job, scope in scopes.items():
            block = scope.get("concurrency")
            # The short form, `concurrency: <group>`, is a bare string.
            group = block.get("group", "") if isinstance(block, dict) else block
            if "publish-rpms" in str(group):
                found[(path.name, job)] = block
    return found


def test_every_known_holder_is_found():
    assert KNOWN_HOLDERS <= set(lock_blocks())


def test_every_holder_queues_instead_of_cancelling():
    wrong = {
        where: block
        for where, block in lock_blocks().items()
        if not isinstance(block, dict)
        or block.get("queue") != "max"
        or block.get("cancel-in-progress") is not False
    }
    assert not wrong, wrong
