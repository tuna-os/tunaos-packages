#!/usr/bin/env python3
"""Put every checksum-locked Tideforge source that ghcr.io lacks there.

One pass over all recipes: a source whose checksum is already a tag in the
ORAS store is left alone, without downloading it. The rest are downloaded,
checked against the recipe's checksum and pushed. A source that fails is
reported and does not stop the others; the exit status is 1 if any did.
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import tideforge_cache
import yaml


def wanted(packages: Path) -> dict[str, str]:
    """{sha256: url} over all recipes. _template is a placeholder."""
    found: dict[str, str] = {}
    for path in sorted(packages.glob("*/package.yaml")):
        if path.parent.name == "_template":
            continue
        for source in tideforge_cache.recipe_sources(yaml.safe_load(path.read_text())):
            found.setdefault(source["sha256"], source["url"])
    return found


def stored(sha256: str) -> bool:
    """True if the store has a tag for this checksum.

    GitHub answers "denied" for a package that does not exist yet, so any
    other answer means "not stored". A real outage then shows as a failed push.
    """
    done = subprocess.run(
        ["oras", "manifest", "fetch", "--descriptor",
         f"{tideforge_cache.ORAS_REPO}:{sha256}"],
        capture_output=True, text=True, timeout=60)
    return done.returncode == 0


def seed(sha256: str, url: str) -> str:
    """-> 'present' or 'pushed'; raises if the source could not be stored."""
    if stored(sha256):
        return "present"
    request = Request(url, headers={"User-Agent": "tunaos-package-factory"})
    with urlopen(request, timeout=300) as reply:  # nosec B310 - schema validates pinned HTTPS sources
        payload = reply.read()
    if hashlib.sha256(payload).hexdigest() != sha256:
        raise RuntimeError("checksum mismatch")
    with tempfile.TemporaryDirectory() as directory:
        tideforge_cache.store(Path(directory), payload)
        if not tideforge_cache.oras_push(Path(directory), sha256):
            raise RuntimeError("push failed")
    return "pushed"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--packages", type=Path, default=Path("packages"))
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    sources = wanted(args.packages)
    count = {"present": 0, "pushed": 0, "failed": 0}

    def one(item: tuple[str, str]) -> tuple[str, str]:
        sha256, url = item
        try:
            return url, seed(sha256, url)
        except Exception as error:  # noqa: BLE001 - one bad source must not stop the rest
            print(f"::error::{url}: {error}", flush=True)
            return url, "failed"

    with ThreadPoolExecutor(args.jobs) as pool:
        for url, result in pool.map(one, sources.items()):
            count[result] += 1
            if result == "pushed":
                print(f"stored {url}", flush=True)
    print(f"{len(sources)} sources: " + ", ".join(f"{n} {k}" for k, n in count.items()))
    return 1 if count["failed"] or not sources else 0


if __name__ == "__main__":
    raise SystemExit(main())
