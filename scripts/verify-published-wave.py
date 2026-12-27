#!/usr/bin/env python3
"""Assert that a published wave is actually in the SERVED index.

This is the #179 lesson, which publish-tideforge-rpms.yml already carries a
verify job for and publish-build-chain-rpms.yml shipped without: a repo that
was never really published sitting behind a green workflow. Every step can
succeed -- build, sign, index, rclone sync -- and the packages still not be
reachable, because "the workflow exited 0" and "dnf can install it" are
different claims and only the second one matters.

WHAT IT CHECKS

Every binary RPM in the staged wave must appear as a <location href> in the
served repository's primary index. That is stronger than fetching repomd.xml
(which proves a repo exists, not that it contains this wave) and needs no
knowledge of package names, so it works for any family.

TWO THINGS IT HAS TO MODEL

  '+' RENAMING   publish-rpm-wave.sh renames '+' (and '^') to '.', because
                 librepo percent-encodes '+' while the repo.tunaos.org worker
                 looks up raw paths, so those files 404 at install time (run
                 32411090239). The index therefore holds the RENAMED name and
                 a naive comparison against the staged name reports every
                 such package missing.

  SRPMS          excluded from publishing, so they must be excluded here too
                 or every wave looks short.

ON THE URL

The served URL is passed in rather than derived, because write path and read
path are NOT always the same: manifests/package-factory.yaml records that
rpm/el10/x86_64 404s while repo/10/x86_64 serves. For the build-chain
families they do coincide (xfce/10-stream-x86_64, xfce/44-x86_64 and
hummingbird/20251124-* all serve at their r2_path, verified by request), but
deriving it here would bake in an assumption that is false one target over.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from rpm_primary_index import read_primary  # noqa: E402

TIMEOUT = 60
FETCH_ATTEMPTS = 6


def published_names(staged: Path) -> set[str]:
    """Filenames as they will appear in the index, after the '+' and '^' rename."""
    return {
        p.name.replace("+", ".").replace("^", ".")
        for p in staged.rglob("*.rpm")
        if not p.name.endswith(".src.rpm")
    }


def fetch(
    url: str,
    *,
    attempts: int = FETCH_ATTEMPTS,
    timeout: int = TIMEOUT,
    sleeper=None,
) -> bytes:
    if sleeper is None:
        sleeper = time.sleep
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as fh:
                return fh.read()
        except Exception as exc:
            if attempt == attempts - 1:
                raise RuntimeError(
                    f"could not read the served index at {url}: {exc}"
                ) from exc
            delay = 2 ** (attempt + 1)
            sleeper(delay)
    raise AssertionError("unreachable")


def primary_href(repomd: bytes) -> str | None:
    """The primary index's location, from repomd.xml."""
    # Deliberately a regex rather than an XML parse: repomd.xml is namespaced
    # and tiny, and the one thing needed is unambiguous in the raw text.
    for block in re.findall(rb'<data[^>]*type="primary"[^>]*>.*?</data>',
                            repomd, re.S):
        m = re.search(rb'<location[^>]*href="([^"]+)"', block)
        if m:
            return m.group(1).decode()
    return None


def indexed_names(served_url: str) -> set[str]:
    base = served_url.rstrip("/") + "/"
    repomd_url = base + "repodata/repomd.xml"
    repomd = fetch(repomd_url)
    href = primary_href(repomd)
    if not href:
        raise RuntimeError(f"no primary index in {repomd_url}")
    primary_url = base + href
    raw = read_primary(href, fetch(primary_url))
    # Index hrefs are repo-relative paths; only the basename is comparable.
    return {h.decode().rsplit("/", 1)[-1]
            for h in re.findall(rb'<location[^>]*href="([^"]+)"', raw)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--served-url", required=True)
    ap.add_argument("--staged", required=True, type=Path)
    args = ap.parse_args(argv)

    expected = published_names(args.staged)
    if not expected:
        print(f"ERROR: no binary RPMs under {args.staged}; nothing to verify",
              file=sys.stderr)
        return 2

    try:
        served = indexed_names(args.served_url)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    missing = sorted(expected - served)
    print(f"==> {len(expected)} published, {len(served)} in the served index "
          f"at {args.served_url}")
    if missing:
        print(f"ERROR: {len(missing)} published package(s) are NOT in the "
              f"served index -- the workflow went green and the repo did not "
              f"actually receive them:", file=sys.stderr)
        for name in missing[:40]:
            print(f"  {name}", file=sys.stderr)
        if len(missing) > 40:
            print(f"  ... and {len(missing) - 40} more", file=sys.stderr)
        return 1

    print(f"==> all {len(expected)} published package(s) are served")
    return 0


if __name__ == "__main__":
    sys.exit(main())
