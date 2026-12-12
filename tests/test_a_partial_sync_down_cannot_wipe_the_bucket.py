"""A swallowed pull-down failure deletes packages from the served repo.

Every publisher here does pull-down -> sign/index -> push-up, and the push
(ghcr_repo_mirror.py push, or repo-store.sh up) makes the DESTINATION MATCH THE
SOURCE. So the push at the end deletes from the served prefix anything that is
not in the local tree. If the pull at the start partially fails and the
failure is swallowed, the push erases exactly the objects that failed to
arrive. (It was `rclone sync` against R2 when this was learned; the shape is
the same against GHCR.)

That is #124 / INCIDENT-repo-wipe-gnome, and it happened again: between
2026-08-20 and 2026-08-25, repo/10/x86_64 lost ~160 served package names,
among them gdk-pixbuf2, harfbuzz, gnome-desktop3 and malcontent (#519).

Those are dependencies, not leaves. gnome-shell, mutter and gtk4 were still
IN the index -- so dnf reported them as BROKEN rather than unavailable, and
`--skip-unavailable` dropped gtk4 plus 17 others without failing the build.
tunaOS then published `hummingbird:gnome` with 410 packages: gnome
wallpapers, gnome docs, and no GNOME. The first thing that noticed was a
boot gate timing out 15 minutes later.

publish-rpm-wave.sh's NEVER SHRINK guard cannot catch this. It counts RPMs
in the local tree, and the lost files were never pulled down to be counted.
The guard has to live at the pull-down: it must never be swallowed, and it
must run before the push.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PULL = re.compile(r"ghcr_repo_mirror\.py pull|repo-store\.sh down")
PUSH = re.compile(r"ghcr_repo_mirror\.py push|repo-store\.sh up")
# The read-only R2 -> GHCR copy tool pushes what it pulled from R2, not a
# pull-down/push-up of the same served prefix.
NOT_A_PUBLISHER = {"mirror-r2-prefix-to-ghcr.yml"}


def _publishers():
    """Workflows that pull a served prefix down and later push it back up."""
    out = []
    for f in sorted(WORKFLOWS.glob("*.yml")):
        if f.name in NOT_A_PUBLISHER:
            continue
        text = f.read_text(encoding="utf-8")
        if PULL.search(text) and PUSH.search(text):
            out.append((f, text))
    return out


def _code_lines(text):
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            yield s


def test_there_is_something_to_check():
    """Guard the guard: a rename must not silently empty this suite."""
    names = {path.name for path, _ in _publishers()}
    for expected in ("publish-build-chain-rpms.yml", "publish-tideforge-rpms.yml",
                     "publish-tideforge-debs.yml", "publish-tideforge-arch.yml",
                     "publish-tideforge-gentoo.yml", "build.yml"):
        assert expected in names, (
            f"{expected} no longer matches the pull-down/push-up shape -- either "
            "it was renamed or this test has gone blind")


def test_no_publisher_swallows_its_pull_down():
    offenders = []
    for path, text in _publishers():
        lines = list(_code_lines(text))
        for i, s in enumerate(lines):
            if not PULL.search(s):
                continue
            # The command and any backslash continuation lines.
            stmt = [s]
            j = i
            while stmt[-1].endswith("\\") and j + 1 < len(lines):
                j += 1
                stmt.append(lines[j])
            if stmt[-1].endswith("|| true"):
                offenders.append(f"{path.name}: {' '.join(stmt)}")
    assert not offenders, (
        "a pull-down whose failure is swallowed by `|| true`; the push in "
        "the same job will DELETE whatever failed to come down:\n  "
        + "\n  ".join(offenders)
    )


def test_the_pull_happens_before_the_push():
    for path, text in _publishers():
        code = "\n".join(_code_lines(text))
        down = PULL.search(code).start()
        up = PUSH.search(code).start()
        assert down < up, (
            f"{path.name}: the pull-down must run before the push to be able "
            "to prevent the deletion"
        )
