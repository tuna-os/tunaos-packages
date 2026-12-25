#!/usr/bin/env python3
"""Push a package repository tree to GHCR as one layer per file, and verify it.

The Worker in workers/repo-proxy.ts serves a GHCR_ROUTES prefix from this
layout: each layer's org.opencontainers.image.title is the file's path under
the prefix, and the layer digest is the SHA-256 of the file's bytes. One tag is
an OCI index of part manifests, so a tree can hold more files than one
manifest allows.

  push    upload the tree, verify the new index, only then point
          <repository>:<tag> at it, and print the index digest
  verify  check that <repository>@<digest> holds exactly the tree's files
  pull    download <repository>:<tag> into an empty folder and verify it,
          then drop the files an --exclude pattern names
  route   print the <repository>:<tag> that GHCR_ROUTES gives a prefix, or
          nothing when the site does not serve that prefix
  served  download every file of <repository>:<tag> from <base-url>/<prefix>
          and check its SHA-256, so a routed prefix is proven end to end
"""
from __future__ import annotations

import argparse
import contextlib
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

TITLE = "org.opencontainers.image.title"
ARTIFACT_TYPE = "application/vnd.tunaos.repo-files.v1"
FILES_PER_MANIFEST = 4000


def tree_files(root: Path) -> dict[str, str]:
    """Map each regular file's relative path to its sha256 digest."""
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            # A repository alias (an Arch .db link, say) is served as the bytes
            # it points to, so the Worker needs no link logic.
            target = path.resolve()
            if not target.is_file() or root.resolve() not in target.parents:
                raise SystemExit(f"{path}: link leaves the tree or is not a file")
        elif not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith("/") or ".." in rel.split("/"):
            raise SystemExit(f"{rel}: unsafe path")
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        files[rel] = f"sha256:{digest.hexdigest()}"
    if not files:
        raise SystemExit(f"{root}: no files; refusing to publish an empty repository")
    return files


def run(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(args, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE).stdout


def pushed_digest(text: str, what: str) -> str:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", text):
        raise SystemExit(f"{what}: oras reported no sha256 digest for what it pushed")
    return text


def push(root: Path, repository: str, tag: str) -> str:
    files = tree_files(root)
    names = list(files)
    parts = []
    for start in range(0, len(names), FILES_PER_MANIFEST):
        index = start // FILES_PER_MANIFEST
        chunk = names[start:start + FILES_PER_MANIFEST]
        part = f"ghcr.io/{repository}:{tag}-part-{index}"
        # oras reads a link's target bytes and names the layer by the link.
        # Digests come from the pushes themselves: GHCR can answer a resolve
        # of an existing tag with its previous digest just after a write.
        out = run("oras", "push", "--artifact-type", ARTIFACT_TYPE,
                  "--format", "go-template={{.digest}}", part, *chunk, cwd=root)
        parts.append(pushed_digest(out.strip(), part))
    # No tag yet: clients read <tag>, so it moves only once the index is good.
    reference = f"ghcr.io/{repository}"
    out = run("oras", "manifest", "index", "create", reference, *parts)
    line = re.search(r"^Digest: (\S+)$", out, re.MULTILINE)
    digest = pushed_digest(line.group(1) if line else "", reference)
    # The caller reads the digest, and nothing else, from stdout.
    with contextlib.redirect_stdout(sys.stderr):
        verify(root, repository, digest)
    run("oras", "tag", f"{reference}@{digest}", tag)
    return digest


def remote_files(repository: str, digest: str) -> dict[str, str]:
    top = json.loads(run("oras", "manifest", "fetch", f"ghcr.io/{repository}@{digest}"))
    manifests = [m["digest"] for m in top.get("manifests", [])] or [digest]
    files: dict[str, str] = {}
    for ref in manifests:
        manifest = top if ref == digest else json.loads(
            run("oras", "manifest", "fetch", f"ghcr.io/{repository}@{ref}"))
        for layer in manifest.get("layers", []):
            title = layer.get("annotations", {}).get(TITLE)
            if title is None:
                continue
            if title in files and files[title] != layer["digest"]:
                raise SystemExit(f"{title}: named twice with different content")
            files[title] = layer["digest"]
    return files


def verify(root: Path, repository: str, digest: str) -> None:
    local = tree_files(root)
    remote = remote_files(repository, digest)
    missing = sorted(set(local) - set(remote))
    extra = sorted(set(remote) - set(local))
    changed = sorted(n for n in set(local) & set(remote) if local[n] != remote[n])
    for label, items in (("missing", missing), ("extra", extra), ("changed", changed)):
        for name in items[:20]:
            print(f"::error::{label}: {name}", file=sys.stderr)
    if missing or extra or changed:
        raise SystemExit(f"{len(missing)} missing, {len(extra)} extra, {len(changed)} changed")
    print(f"verified {len(local)} files in ghcr.io/{repository}@{digest}")


def resolve_or_none(repository: str, tag: str) -> str | None:
    """The tag's digest, or None only when the registry says it does not exist."""
    result = subprocess.run(
        ("oras", "resolve", f"ghcr.io/{repository}:{tag}"),
        check=False, text=True, capture_output=True)
    if result.returncode == 0:
        return result.stdout.strip()
    if "not found" in result.stderr or "name unknown" in result.stderr:
        return None
    sys.stderr.write(result.stderr)
    raise SystemExit(f"cannot resolve ghcr.io/{repository}:{tag}")


def pull(destination: Path, repository: str, tag: str,
         excludes: tuple[str, ...] = ()) -> str:
    """Download every part of <repository>:<tag> into an empty folder."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise SystemExit(f"{destination}: not empty; refusing to mix trees")
    digest = resolve_or_none(repository, tag)
    if digest is None:
        # A routed prefix that was never published: the GHCR twin of the R2
        # sync-down's "directory not found" first publish. Any other failure
        # to resolve still stops the job.
        print(f"no ghcr.io/{repository}:{tag} yet; first publish", file=sys.stderr)
        return ""
    top = json.loads(run("oras", "manifest", "fetch", f"ghcr.io/{repository}@{digest}"))
    for ref in [m["digest"] for m in top.get("manifests", [])] or [digest]:
        run("oras", "pull", "--output", str(destination), f"ghcr.io/{repository}@{ref}")
    verify(destination, repository, digest)
    drop_excluded(destination, excludes)
    return digest


def excluded(rel: str, patterns: tuple[str, ...]) -> bool:
    """rclone's --exclude reading: a pattern with no slash names a file at any
    depth; one with a slash is matched against the whole path."""
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(rel if "/" in pat else name, pat) for pat in patterns)


def drop_excluded(root: Path, patterns: tuple[str, ...]) -> None:
    """Remove pulled files the caller's sync-down never asked for, as the R2
    sync-down's --exclude never fetched them: the publisher regenerates them."""
    if not patterns:
        return
    for path in sorted(root.rglob("*"), reverse=True):
        rel = path.relative_to(root).as_posix()
        if (path.is_file() or path.is_symlink()) and excluded(rel, patterns):
            path.unlink()
        elif path.is_dir() and not path.is_symlink() and not any(path.iterdir()):
            path.rmdir()


WRANGLER = Path(__file__).resolve().parents[1] / "workers" / "wrangler.toml"


def route(prefix: str, wrangler: Path = WRANGLER) -> str:
    """The GHCR artifact for this prefix in production, or "" when unrouted."""
    routes = json.loads(tomllib.loads(wrangler.read_text())["vars"]["GHCR_ROUTES"])
    key = prefix.strip("/")
    # A file name at the bucket root (public.gpg) is its own key, as in
    # workers/repo-proxy.ts; every other prefix is a folder, keyed with its
    # trailing slash.
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+", key):
        return routes.get(key, "")
    key += "/"
    if key in routes:
        return routes[key]
    # A route on a parent folder serves this prefix from an artifact that a
    # publisher of this prefix alone cannot write, and a route on a child
    # folder serves part of what it would publish. Either way its writes
    # would never reach the site, so stop instead of answering "unrouted".
    for other in routes:
        if other.endswith("/") and (key.startswith(other) or other.startswith(key)):
            raise SystemExit(f"{key} overlaps the GHCR route {other}: route the "
                             "publisher's own prefix, not a parent or child of it")
    return ""


def served(base_url: str, prefix: str, repository: str, tag: str) -> None:
    """Fetch each artifact file over HTTP and compare it with its layer digest."""
    digest = run("oras", "resolve", f"ghcr.io/{repository}:{tag}").strip()
    files = remote_files(repository, digest)
    bad = []
    for name, want in sorted(files.items()):
        url = f"{base_url.rstrip('/')}/{prefix.strip('/')}/{name}"
        request = urllib.request.Request(url, headers={"User-Agent": "tunaos-repo-check"})
        hasher = hashlib.sha256()
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                for chunk in iter(lambda: response.read(1 << 20), b""):
                    hasher.update(chunk)
        except OSError as err:
            bad.append(f"{url}: {err}")
            continue
        if f"sha256:{hasher.hexdigest()}" != want:
            bad.append(f"{url}: served bytes differ from {want}")
    for line in bad[:20]:
        print(f"::error::{line}", file=sys.stderr)
    if bad:
        raise SystemExit(f"{len(bad)} of {len(files)} files not served as published")
    print(f"served {len(files)} files from {base_url} match ghcr.io/{repository}@{digest}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("push")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--repository", required=True)
    p.add_argument("--tag", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--tree", type=Path, required=True)
    v.add_argument("--repository", required=True)
    v.add_argument("--digest", required=True)
    pl = sub.add_parser("pull")
    pl.add_argument("--destination", type=Path, required=True)
    pl.add_argument("--repository", required=True)
    pl.add_argument("--tag", required=True)
    pl.add_argument("--exclude", action="append", default=[])
    r = sub.add_parser("route")
    r.add_argument("--prefix", required=True)
    sv = sub.add_parser("served")
    sv.add_argument("--base-url", default="https://repo.tunaos.org")
    sv.add_argument("--prefix", required=True)
    sv.add_argument("--repository", required=True)
    sv.add_argument("--tag", required=True)
    args = parser.parse_args()
    if args.command == "push":
        print(push(args.tree, args.repository, args.tag))
    elif args.command == "verify":
        verify(args.tree, args.repository, args.digest)
    elif args.command == "pull":
        print(pull(args.destination, args.repository, args.tag, tuple(args.exclude)))
    elif args.command == "served":
        served(args.base_url, args.prefix, args.repository, args.tag)
    else:
        print(route(args.prefix))


if __name__ == "__main__":
    main()
