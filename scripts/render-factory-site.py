#!/usr/bin/env python3
"""Render the factory's own measurements into a browsable page.

`docs/FACTORY-STATUS.md` answers "what has the factory built" for someone
already reading the repository. Nothing answers it for someone who is not:
the contract lives in `manifests/package-factory.yaml`, the measurement in
`docs/factory-status.json`, the build cells in `manifests/package-builds.yaml`,
and reconciling the three is a job people were doing by hand.

This renders all three into one self-contained page for GitHub Pages. It is a
VIEW, never a source: every number here is read from the artifacts the factory
already generates, so the page cannot claim a coverage the measurement does
not support. If the measurement is stale the page says so in the header rather
than presenting old numbers as current -- the same reasoning as the staleness
alarm in scripts/factory-status.py.

Deliberately dependency-free output: one HTML file, styles inlined, no CDN, no
build toolchain. Pages serves it as-is and it opens from disk.

Usage:

    scripts/render-factory-site.py [--out site] [--now ISO8601]

`--now` exists so the tests can pin "days since measurement" without freezing
the clock globally.
"""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import factory_contract  # noqa: E402
from factory_status_view import *  # noqa: E402,F401,F403
from factory_status_view import render  # noqa: E402
from repository_browser_view import *  # noqa: E402,F401,F403
from repository_browser_view import write_browser  # noqa: E402
from site_shell import *  # noqa: E402,F401,F403
from site_shell import load, parse_iso  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]

STATUS_JSON = ROOT / "docs" / "factory-status.json"
CONTRACT = ROOT / "manifests" / "package-factory.yaml"
CELLS = ROOT / "manifests" / "package-builds.yaml"
REPO_CONTENTS = ROOT / "docs" / "repo-contents.json"


def publish(out: pathlib.Path, page: str, contents: dict | None,
            contract: dict, now: dt.datetime) -> int:
    """Write the output tree; return the package-browser pages written.

    0 when there is no repo-contents snapshot: the browser is omitted then.
    """
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    written = 0
    if contents is not None:
        written = write_browser(contents, contract, out, now)
    # Pages runs Jekyll over the artifact unless told not to, and Jekyll
    # silently drops files beginning with an underscore.
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=pathlib.Path,
                        default=ROOT / "site")
    parser.add_argument("--status", type=pathlib.Path, default=STATUS_JSON)
    parser.add_argument("--contract", type=pathlib.Path, default=CONTRACT)
    parser.add_argument("--cells", type=pathlib.Path, default=CELLS)
    parser.add_argument("--repo-contents", type=pathlib.Path,
                        default=REPO_CONTENTS,
                        help="snapshot of the served indexes from "
                             "scripts/snapshot-repo-contents.py; the package "
                             "browser is omitted if it is absent")
    parser.add_argument("--now", default=None,
                        help="ISO 8601 instant to measure staleness against "
                             "(default: now, UTC)")
    args = parser.parse_args(argv)

    now = (parse_iso(args.now) if args.now
           else dt.datetime.now(dt.UTC))
    # Absent is a legitimate state, not an error: a checkout has no snapshot
    # until something fetches one, and the status page must still render.
    contents = (load(args.repo_contents)
                if args.repo_contents and args.repo_contents.is_file()
                else None)
    contract = factory_contract.load_contract(args.contract)
    page = render(load(args.status), contract, load(args.cells),
                  now, contents)

    written = publish(args.out, page, contents, contract, now)
    if contents is not None:
        print(f"wrote {written} package-browser pages")
    print(f"wrote {args.out / 'index.html'} ({len(page)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
