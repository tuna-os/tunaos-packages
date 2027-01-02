#!/usr/bin/env python3
"""Point packages/tuna-desktop at an upstream release tag.

Given a tuna-desktop tag (v1.0.0 or a prerelease such as v1.0.0-beta.1):

1. downloads the tag archive and records its sha256;
2. runs `cargo vendor --locked --versioned-dirs` in it and packs `vendor/`
   as a deterministic tar (sorted names, uid/gid 0, normalized modes, the
   tag commit's time as mtime, `gzip -n -9`), packing twice to prove the
   hash is stable;
3. proves the closure in a fresh extraction of the archive with the recipe's
   own cargo config: `cargo metadata --locked --offline`;
4. compares that asset with release `tuna-desktop-vendor-<tag>` of
   tuna-os/tunaos-packages, creating the release first with --publish, and
   re-downloads the published asset to check its hash;
5. rewrites the recipe in place: version, release, source, vendor asset,
   TUNA_VERSION and the verify smoke's want=, dropping PLACEHOLDER comments.

A tag with a runa/ workspace (beta.5 on) gets a second asset, in release
`tuna-desktop-runa-vendor-<tag>`: the patched Rune and rune-adwaita checkouts
that runa/setup fetches, and runa's own vendored crates. It goes through the
same packing, offline proof and release check. The recipe does not use it yet.

Edits are surgical line replacements, like bump-github-release-recipe.py;
every one must match exactly once or the script stops without writing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import tideforge  # noqa: E402

UPSTREAM = "tuna-os/tuna-desktop"
PACKAGES = "tuna-os/tunaos-packages"
GITHUB_HOST = "github.com"
RECIPE = ROOT / "packages" / "tuna-desktop" / "package.yaml"
VENDOR_FILENAME = "tuna-desktop-vendor.tar.gz"
# What the Runa asset adds to the tag's tree.
RUNA_PATHS = ("runa/.deps/rune", "runa/.deps/rune-adwaita", "runa/vendor")
# Goes in runa/.cargo/config.toml, where it wins over the root workspace's.
RUNA_CARGO_CONFIG = """\
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"

[net]
offline = true
"""
TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)(?:-([A-Za-z][0-9A-Za-z.]*))?")


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def parse_tag(tag: str) -> tuple[str, str]:
    """`v1.0.0-beta.1` -> (`1.0.0-beta.1` reported by --version, `1.0.0~beta.1` recipe version)."""
    match = TAG.fullmatch(tag)
    if not match:
        fail(f"{tag!r} is not a vX.Y.Z or vX.Y.Z-<prerelease> tag")
    semver = tag[1:]
    version = match.group(1) + (f"~{match.group(2)}" if match.group(2) else "")
    return semver, version


def source_url(tag: str) -> str:
    return f"https://github.com/{UPSTREAM}/archive/refs/tags/{tag}.tar.gz"


def vendor_release(tag: str, kind: str = "vendor") -> str:
    """`kind` is `vendor` (the root workspace) or `runa-vendor`."""
    return f"tuna-desktop-{kind}-{tag}"


def vendor_filename(kind: str = "vendor") -> str:
    return f"tuna-desktop-{kind}.tar.gz"


def vendor_url(tag: str, kind: str = "vendor") -> str:
    return (f"https://github.com/{PACKAGES}/releases/download/"
            f"{vendor_release(tag, kind)}/{vendor_filename(kind)}")


def _sub_once(text: str, pattern: str, replacement: str, what: str) -> str:
    updated, count = re.subn(pattern, replacement, text, flags=re.M)
    if count != 1:
        fail(f"recipe: expected exactly one {what}, found {count}")
    return updated


def rewrite_recipe(text: str, tag: str, source_sha256: str, vendor_sha256: str,
                   runa_sha256: str | None = None) -> str:
    """The recipe text pointed at `tag`, with the given archive hashes.

    A recipe that builds Runa names its asset too; `runa_sha256` is then required.
    """
    semver, version = parse_tag(tag)
    for name, value in (("source", source_sha256), ("vendor", vendor_sha256)):
        if not re.fullmatch(r"[0-9a-f]{64}", value) or value == "0" * 64:
            fail(f"{name} sha256 must be a real lowercase SHA-256, got {value!r}")
    old = yaml.safe_load(text)
    text = re.sub(r"^# PLACEHOLDER:.*\n(?:#.*\n)*", "", text, flags=re.M)
    text = _sub_once(text, r'^version: .*$', f'version: "{version}"', "top-level version")
    if str(old["version"]) != version:
        text = _sub_once(text, r"^release: .*$", "release: 1", "top-level release")
    text = _sub_once(
        text,
        r"^source:\n  url: .*\n  sha256: .*\n  directory: .*$",
        f'source:\n  url: {source_url(tag)}\n  sha256: "{source_sha256}"\n  directory: tuna-desktop-{semver}',
        "source block (url, sha256, directory)",
    )
    text = _sub_once(
        text,
        rf"^  - url: https://github\.com/{re.escape(PACKAGES)}/releases/download/[^/\s]+/{re.escape(VENDOR_FILENAME)}\n    sha256: .*$",
        f'  - url: {vendor_url(tag)}\n    sha256: "{vendor_sha256}"',
        "vendor asset source",
    )
    runa_pattern = (rf"^  - url: https://github\.com/{re.escape(PACKAGES)}/releases/download/[^/\s]+/"
                    rf"{re.escape(vendor_filename('runa-vendor'))}\n    sha256: .*$")
    if re.search(runa_pattern, text, flags=re.M):
        if runa_sha256 is None or not re.fullmatch(r"[0-9a-f]{64}", runa_sha256) or runa_sha256 == "0" * 64:
            fail(f"runa sha256 must be a real lowercase SHA-256, got {runa_sha256!r}; "
                 f"{tag} needs a runa/ workspace for the recipe's Runa source")
        text = _sub_once(text, runa_pattern,
                         f'  - url: {vendor_url(tag, "runa-vendor")}\n    sha256: "{runa_sha256}"',
                         "Runa vendor asset source")
    text = _sub_once(text, r"^    TUNA_VERSION: .*$", f"    TUNA_VERSION: {tag}", "TUNA_VERSION")
    text = _sub_once(text, r"^    want=[^;\s]*;$", f"    want={semver};", "verify smoke want=")
    if "PLACEHOLDER" in text:
        fail("recipe still mentions PLACEHOLDER after the rewrite")
    return text


def check_recipe(recipe: dict) -> None:
    """The recipe's version, TUNA_VERSION, smoke and source agree on one tag."""
    tag = recipe["build"]["environment"]["TUNA_VERSION"]
    semver, version = parse_tag(tag)
    if str(recipe["version"]) != version:
        fail(f"version {recipe['version']!r} does not match TUNA_VERSION {tag} (expected {version!r})")
    if f"want={semver};" not in recipe["verify"]["smoke"]:
        fail(f"verify smoke does not expect {semver}")
    if recipe["source"]["url"] != source_url(tag) or recipe["source"]["directory"] != f"tuna-desktop-{semver}":
        fail(f"source is not the {tag} tag archive")
    vendor = [item for item in recipe["sources"] if item.get("filename") == VENDOR_FILENAME]
    if len(vendor) != 1 or vendor[0]["url"] != vendor_url(tag):
        fail(f"vendor asset is not {vendor_release(tag)}")
    runa = [item for item in recipe["sources"] if item.get("filename") == vendor_filename("runa-vendor")]
    if len(runa) > 1 or runa and runa[0]["url"] != vendor_url(tag, "runa-vendor"):
        fail(f"Runa vendor asset is not {vendor_release(tag, 'runa-vendor')}")
    for target in recipe["targets"]:
        tideforge.validate(recipe, target)


def download(url: str, destination: Path) -> str:
    request = Request(url, headers={"User-Agent": "tunaos-package-factory"})
    digest = hashlib.sha256()
    with urlopen(request) as response, destination.open("wb") as out:  # nosec B310 - fixed GitHub URLs
        for block in iter(lambda: response.read(1 << 20), b""):
            digest.update(block)
            out.write(block)
    return digest.hexdigest()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def extract(archive: Path, destination: Path, top: str) -> tuple[Path, int]:
    """Extract the tag archive; return its root and the commit time GitHub stamps on it."""
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True)
    with tarfile.open(archive) as tar:
        root = next((m for m in tar.getmembers() if m.name.rstrip("/") == top), None)
        if root is None or not root.isdir():
            fail(f"tag archive has no top-level {top}/")
        tar.extractall(destination, filter="data")
    return destination / top, int(root.mtime)


def pack_vendor(source: Path, epoch: int, output: Path,
                paths: tuple[str, ...] = ("vendor",)) -> None:
    subprocess.run(
        f"set -o pipefail; tar --sort=name --format=gnu --owner=0 --group=0 --numeric-owner --mtime=@{epoch}"
        " --mode=u+rwX,go+rX,go-w --exclude=.git -C . -cf - " + " ".join(paths)
        + " | gzip -n -9 > " + str(output),
        shell=True, check=True, cwd=source, executable="/bin/bash",
    )


def vendor_runa(tree: Path) -> None:
    """Run upstream's setup (it fetches and patches Rune), then vendor runa's crates."""
    # Upstream's script: it gets no token of the job that can write releases.
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    subprocess.run([str(tree / "runa" / "setup")], cwd=tree, check=True, env=env)
    subprocess.run(
        ["cargo", "vendor", "--locked", "--versioned-dirs",
         "--manifest-path", "runa/Cargo.toml", "runa/vendor"],
        cwd=tree, check=True, stdout=subprocess.DEVNULL, env=env,
    )


def offline_metadata(archive: Path, vendor: Path, top: str, cargo_config: str, workdir: Path,
                     workspace: str = ".") -> None:
    tree, _ = extract(archive, workdir, top)
    with tarfile.open(vendor) as tar:
        tar.extractall(tree, filter="data")
    tree = tree / workspace
    (tree / ".cargo").mkdir(exist_ok=True)
    (tree / ".cargo" / "config.toml").write_text(cargo_config)
    # An empty CARGO_HOME: the caller's holds what `cargo vendor` fetched, which
    # would satisfy a git source that cargo_config does not replace.
    with tempfile.TemporaryDirectory(dir=workdir) as cargo_home:
        subprocess.run(
            ["cargo", "metadata", "--locked", "--offline", "--format-version", "1"],
            cwd=tree, check=True, stdout=subprocess.DEVNULL,
            env={**os.environ, "CARGO_HOME": cargo_home},
        )


def release_asset_sha(tag: str, workdir: Path, kind: str = "vendor") -> str | None:
    result = subprocess.run(
        ["gh", "api", "--hostname", GITHUB_HOST, "--method", "GET",
         f"repos/{PACKAGES}/releases/tags/{quote(vendor_release(tag, kind), safe='')}",
         "--include", "--silent"],
        stdout=subprocess.PIPE, text=True,
    )
    statuses = re.findall(r"^HTTP/\S+ (\d{3})[^\r\n]*", result.stdout, flags=re.M)
    status = int(statuses[-1]) if statuses else None
    if status == 404 and result.returncode != 0:
        return None
    if result.returncode != 0 or status != 200:
        fail(f"vendor release lookup failed (HTTP {status or 'unknown'}, gh exit {result.returncode})")
    return download(vendor_url(tag, kind), workdir / f"published-{kind}.tar.gz")


def publish(tag: str, vendor: Path, digest: str, kind: str = "vendor") -> None:
    subject = "Immutable offline Cargo dependencies"
    generated = "Generated with"
    if kind == "runa-vendor":
        subject = "Immutable offline sources of the Runa workspace (runa/)"
        generated = ("The Rune and rune-adwaita checkouts of `runa/setup`, patched, and "
                     "runa's crates from")
    notes = (
        f"{subject} for Tuna Desktop tag {tag} ({UPSTREAM}). "
        f"{generated} `cargo vendor --locked --versioned-dirs`, packed as a deterministic tar "
        "(sorted names, uid/gid 0, normalized modes, the tag commit's time as mtime, `gzip -n -9`) "
        "by scripts/prepare-tuna-desktop-release.py. Offline locked metadata resolution "
        "(`cargo metadata --locked --offline`) passed against the vendor directory. This asset "
        "contains source dependencies, not an installable desktop release.\n\n"
        f"SHA-256: `{digest}`."
    )
    result = subprocess.run(
        ["gh", "api", "--hostname", GITHUB_HOST, "--method", "POST",
         f"repos/{PACKAGES}/releases", "--input", "-"],
        input=json.dumps({
            "tag_name": vendor_release(tag, kind),
            "name": f"tuna-desktop {kind.replace('-', ' ')} {tag}",
            "body": notes,
            "draft": False,
            "prerelease": False,
            "make_latest": "false",
        }),
        text=True, stdout=subprocess.PIPE, check=True,
    )
    release = json.loads(result.stdout)
    upload_url = release["upload_url"].split("{", 1)[0]
    if upload_url != f"https://uploads.github.com/repos/{PACKAGES}/releases/{release['id']}/assets":
        fail("created release returned an unexpected upload URL")
    subprocess.run(
        ["gh", "api", "--hostname", GITHUB_HOST, "--method", "POST",
         f"{upload_url}?name={quote(vendor_filename(kind), safe='')}",
         "--header", "Content-Type: application/gzip", "--input", str(vendor)],
        check=True, stdout=subprocess.DEVNULL,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="upstream tag, e.g. v1.0.0-beta.1")
    parser.add_argument("--recipe", type=Path, default=RECIPE)
    parser.add_argument("--publish", action="store_true",
                        help=f"create release {vendor_release('<tag>')} when it does not exist yet")
    parser.add_argument("--keep", type=Path, help="work directory to keep (default: temporary)")
    args = parser.parse_args()
    semver, _ = parse_tag(args.tag)
    top = f"tuna-desktop-{semver}"
    original = args.recipe.read_text()
    cargo_config = yaml.safe_load(original)["build"]["cargo_config"]
    workdir = args.keep or Path(tempfile.mkdtemp(prefix="tuna-desktop-release-"))
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        archive = workdir / f"{top}.tar.gz"
        source_sha = download(source_url(args.tag), archive)
        print(f"source {source_url(args.tag)}\n  sha256 {source_sha}")
        tree, epoch = extract(archive, workdir / "vendor-build", top)
        subprocess.run(["cargo", "vendor", "--locked", "--versioned-dirs", "vendor"],
                       cwd=tree, check=True, stdout=subprocess.DEVNULL)
        vendor = workdir / VENDOR_FILENAME
        pack_vendor(tree, epoch, vendor)
        vendor_sha = sha256(vendor)
        pack_vendor(tree, epoch, workdir / "repack.tar.gz")
        if sha256(workdir / "repack.tar.gz") != vendor_sha:
            fail("vendor tar is not reproducible: two packs of the same tree differ")
        offline_metadata(archive, vendor, top, cargo_config, workdir / "offline-check")
        print(f"vendor {VENDOR_FILENAME}\n  sha256 {vendor_sha} (reproducible, offline metadata OK)")
        assets = [("vendor", vendor, vendor_sha)]
        if (tree / "runa" / "setup").is_file():
            vendor_runa(tree)
            runa = workdir / vendor_filename("runa-vendor")
            pack_vendor(tree, epoch, runa, paths=RUNA_PATHS)
            runa_sha = sha256(runa)
            pack_vendor(tree, epoch, workdir / "repack.tar.gz", paths=RUNA_PATHS)
            if sha256(workdir / "repack.tar.gz") != runa_sha:
                fail("runa vendor tar is not reproducible: two packs of the same tree differ")
            offline_metadata(archive, runa, top, RUNA_CARGO_CONFIG, workdir / "offline-check",
                             workspace="runa")
            print(f"vendor {runa.name}\n  sha256 {runa_sha} (reproducible, offline metadata OK)")
            assets.append(("runa-vendor", runa, runa_sha))
        # Everything is built and proven before the first release is touched.
        for kind, path, digest in assets:
            published = release_asset_sha(args.tag, workdir, kind)
            if published is None:
                if not args.publish:
                    fail(f"release {vendor_release(args.tag, kind)} does not exist; rerun with "
                         f"--publish to upload {path} (kept with --keep)")
                publish(args.tag, path, digest, kind)
                published = release_asset_sha(args.tag, workdir, kind)
            if published != digest:
                fail(f"published {vendor_release(args.tag, kind)} asset has sha256 {published}, "
                     f"built {digest}")
            print(f"published {vendor_url(args.tag, kind)} matches")
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)
    runa_sha = next((digest for kind, _, digest in assets if kind == "runa-vendor"), None)
    updated = rewrite_recipe(original, args.tag, source_sha, vendor_sha, runa_sha)
    check_recipe(yaml.safe_load(updated))
    args.recipe.write_text(updated)
    # manifests/catalog.yaml records each recipe's version and source hash;
    # tests/test_catalog_completeness.py fails while it is stale.
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build-catalog.py")], check=True)
    print(f"Updated {args.recipe} and manifests/catalog.yaml to {args.tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
