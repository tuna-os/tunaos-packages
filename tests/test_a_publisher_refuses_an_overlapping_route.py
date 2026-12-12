"""A publisher never writes a prefix that a parent or child route serves.

workers/wrangler.toml's GHCR_ROUTES decides where repo.tunaos.org reads each
prefix, and the publishers write to the same artifact through
scripts/ghcr_repo_mirror.py route. A publisher asking for a folder that sits
inside, or around, a routed folder would write where the site never reads, so
the route lookup refuses the overlap.

Falsification: drop the overlap check from ghcr_repo_mirror.route and
test_a_publisher_stops_when_a_parent_or_child_folder_is_routed fails.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mirror", ROOT / "scripts/ghcr_repo_mirror.py")
mirror = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mirror)


ROUTES = {"pacman/arch/": "tuna-os/tunaos-repo/pacman-arch:current",
          "gnome49/10-stream-x86_64/": "tuna-os/tunaos-repo/gnome49-10-stream-x86_64:current"}


@pytest.mark.parametrize("prefix", ["pacman/arch/x86_64", "pacman", "pacman/"])
def test_a_publisher_stops_when_a_parent_or_child_folder_is_routed(tmp_path, prefix):
    # The Worker serves pacman/arch/x86_64/ from the pacman-arch artifact, but
    # the Arch publisher asks for pacman/arch/x86_64 and would otherwise write
    # where nobody reads.
    (tmp_path / "wrangler.toml").write_text(f"[vars]\nGHCR_ROUTES = '''{json.dumps(ROUTES)}'''\n")
    with pytest.raises(SystemExit, match="overlaps the GHCR route pacman/arch/"):
        mirror.route(prefix, tmp_path / "wrangler.toml")


def test_an_exact_or_unrelated_prefix_still_answers(tmp_path):
    (tmp_path / "wrangler.toml").write_text(f"[vars]\nGHCR_ROUTES = '''{json.dumps(ROUTES)}'''\n")
    assert mirror.route("pacman/arch", tmp_path / "wrangler.toml") == "tuna-os/tunaos-repo/pacman-arch:current"
    assert mirror.route("gnome50/10-stream-x86_64", tmp_path / "wrangler.toml") == ""
