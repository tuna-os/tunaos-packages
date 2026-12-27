#!/usr/bin/env python3
"""Download a Tideforge source archive and verify its pinned SHA-256."""
from __future__ import annotations

import argparse
from pathlib import Path
from urllib.request import Request

import tideforge_cache
import yaml


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=None,
                        help="content-addressed store consulted before the network; "
                             "verified downloads are stored for later fetches")
    args = parser.parse_args()
    recipe = yaml.safe_load(args.recipe.read_text())
    sources = tideforge_cache.recipe_sources(recipe)
    for index, source in enumerate(sources):
        if args.cache_dir is not None:
            payload = tideforge_cache.oras_lookup(args.cache_dir, source["sha256"])
            if payload is not None:
                print(f"source {index} verified from cache ({source['sha256'][:12]})")
                continue
            print(f"source {index} cache miss, downloading ({source['sha256'][:12]})")
        request = Request(source["url"], headers={"User-Agent": "tunaos-package-factory"})
        digest, payload = tideforge_cache.download(request, keep_payload=args.cache_dir is not None)
        if digest != source["sha256"]:
            raise SystemExit(f"source {index} checksum mismatch: expected {source['sha256']}, got {digest}")
        if args.cache_dir is not None:
            assert payload is not None
            tideforge_cache.store(args.cache_dir, payload)
            tideforge_cache.oras_push(args.cache_dir, source["sha256"])
    print(f"{recipe['name']}: {len(sources)} source checksum(s) verified")


if __name__ == "__main__":
    main()
