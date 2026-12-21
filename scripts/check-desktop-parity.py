#!/usr/bin/env python3
"""Minimal, falsifiable desktop parity gate per published edition (#822).

Checks three invariants for each desktop edition against its variant base:
  1. Package count is at or above the base image's count (both non-empty).
  2. Desktop session file is present under wayland-sessions or xsessions.
  3. Edition's core desktop package set is installed for its package manager.

Supports three modes:
  --check-structure   Offline validation of manifests/desktop-parity.yaml.
  --live              Audit published editions from GHCR .packages artifacts
                      and tunaOS matrix-provenance.json.
  Single edition      Check a local image root or explicit package/session files
                      (--variant + --desktop + --packages-file / --image-root).

Exit codes:
  0  All measured editions passed (or enforcement is report-only).
  1  One or more editions failed parity while enforcement is blocking.
  2  Audit/configuration fault (e.g. zero editions measured in --live mode).
"""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import hashlib
import json
import pathlib
import re
import sys
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
import factory_contract  # noqa: E402

DEFAULT_CONTRACT = ROOT / "manifests" / "desktop-parity.yaml"
DEFAULT_FACTORY = ROOT / "manifests" / "package-factory.yaml"
DEFAULT_PROVENANCE_URL = (
    "https://raw.githubusercontent.com/tuna-os/tunaOS/main/docs/matrix-provenance.json"
)
GHCR_TOKEN = "https://ghcr.io/token"
GHCR_API = "https://ghcr.io/v2"
OCI_MANIFEST_ACCEPT = ", ".join((
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
PORTAGE_VERSION_RE = re.compile(r"-[0-9][0-9A-Za-z._-]*$")
USER_AGENT = "tunaos-packages-desktop-parity/1"


def load_yaml(path: pathlib.Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected YAML mapping")
    return data


def load_factory(path: pathlib.Path) -> dict:
    """Return the factory's consumer adapters via the typed contract boundary."""
    contract = factory_contract.load_contract(path)
    return {
        "consumer_adapters": {
            variant: adapter.as_dict()
            for variant, adapter in contract.consumer_adapters.items()
        }
    }


def variant_managers(factory: dict, contract: dict) -> dict[str, str]:
    """Return variant -> package manager across package-factory and extra_variants."""
    managers: dict[str, str] = {}
    for variant, adapter in (factory.get("consumer_adapters") or {}).items():
        if isinstance(adapter, dict) and adapter.get("manager"):
            managers[str(variant)] = str(adapter["manager"])
    for variant, extra in (contract.get("extra_variants") or {}).items():
        if isinstance(extra, dict) and extra.get("manager"):
            managers[str(variant)] = str(extra["manager"])
    return managers


def validate_contract_structure(contract: dict, factory: dict) -> list[str]:
    """Return structural validation errors for manifests/desktop-parity.yaml."""
    errors: list[str] = []
    if contract.get("schema") != 1:
        errors.append(f"unsupported schema: {contract.get('schema')!r}")
    enforcement = contract.get("enforcement")
    if enforcement not in ("report-only", "blocking"):
        errors.append(
            f"enforcement must be 'report-only' or 'blocking', got {enforcement!r}"
        )
    rules = contract.get("rules")
    if not isinstance(rules, dict):
        errors.append("rules must be a mapping")
    else:
        delta = rules.get("min_package_delta_above_base")
        if not isinstance(delta, int) or isinstance(delta, bool) or delta < 0:
            errors.append(
                "rules.min_package_delta_above_base must be a non-negative integer"
            )
    desktops = contract.get("desktops")
    if not isinstance(desktops, dict) or not desktops:
        errors.append("desktops must be a non-empty mapping")
        return errors

    variant_map = variant_managers(factory, contract)
    exclusions = contract.get("excluded_cells") or {}
    if not isinstance(exclusions, dict):
        errors.append("excluded_cells must be a mapping of variant:desktop to reason")
    else:
        for cell, reason in sorted(exclusions.items()):
            if not isinstance(cell, str) or ":" not in cell:
                errors.append(f"excluded_cells entry {cell!r}: expected variant:desktop")
                continue
            variant, desktop = cell.split(":", 1)
            if variant not in variant_map:
                errors.append(f"excluded_cells entry {cell!r}: unknown variant")
            if desktop not in desktops:
                errors.append(f"excluded_cells entry {cell!r}: unknown desktop")
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"excluded_cells entry {cell!r}: reason must be non-empty")

    managers = set(variant_map.values())
    for desktop, spec in sorted(desktops.items()):
        if not isinstance(spec, dict):
            errors.append(f"desktop {desktop}: entry must be a mapping")
            continue
        globs = spec.get("session_globs")
        if not isinstance(globs, list) or not globs or not all(
            isinstance(g, str) and g.startswith("/usr/share/") for g in globs
        ):
            errors.append(
                f"desktop {desktop}: session_globs must list /usr/share/... patterns"
            )
        components = spec.get("core_components")
        if not isinstance(components, dict) or not components:
            errors.append(f"desktop {desktop}: core_components must be non-empty")
            continue
        for slot, per_pm in sorted(components.items()):
            if not isinstance(per_pm, dict) or not per_pm:
                errors.append(f"{desktop}.{slot}: must map package managers to names")
                continue
            for pm in sorted(managers):
                candidates = per_pm.get(pm, per_pm.get("default"))
                if not isinstance(candidates, list) or not candidates or not all(
                    isinstance(name, str) and name.strip() for name in candidates
                ):
                    errors.append(
                        f"{desktop}.{slot}: no non-empty package list for manager {pm!r}"
                    )
    return errors


def normalize_package_token(token: str, package_manager: str | None = None) -> str:
    """Normalize a single package token from native package databases."""
    name = token.strip()
    if package_manager == "apt" and ":" in name:
        name = name.split(":", 1)[0]
    if package_manager == "portage" or "/" in name:
        if "/" in name:
            name = name.split("/", 1)[1]
        name = PORTAGE_VERSION_RE.sub("", name)
    return name


def parse_package_list(
    lines: Iterable[str], package_manager: str | None = None
) -> set[str]:
    """Parse installed package names, skipping blank lines and # comments."""
    names: set[str] = set()
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        token = line.split()[0]
        normalized = normalize_package_token(token, package_manager)
        if normalized:
            names.add(normalized)
    return names


def read_packages_json(path: pathlib.Path, package_manager: str | None = None) -> set[str]:
    """Extract package names from /usr/share/tunaos/packages.json."""
    data = json.loads(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for pkg in data.get("packages") or []:
        if isinstance(pkg, dict) and pkg.get("name"):
            names.add(normalize_package_token(str(pkg["name"]), package_manager))
    return names


def collect_image_session_files(image_root: pathlib.Path) -> list[str]:
    """List session .desktop paths under an extracted image root."""
    found: list[str] = []
    for rel_dir in ("usr/share/wayland-sessions", "usr/share/xsessions"):
        directory = image_root / rel_dir
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir()):
            if entry.is_file() or entry.is_symlink():
                found.append(f"/{rel_dir}/{entry.name}")
    return found


def match_session_files(paths: Iterable[str], session_globs: list[str]) -> list[str]:
    """Return paths matching any of the declared desktop session globs."""
    matches: list[str] = []
    for raw in paths:
        cleaned = raw.strip()
        if not cleaned:
            continue
        normalized = "/" + cleaned.lstrip("./")
        if any(fnmatch.fnmatchcase(normalized, pattern) for pattern in session_globs):
            matches.append(normalized)
    return sorted(set(matches))


def evaluate_edition(
    *,
    variant: str,
    desktop: str,
    package_manager: str,
    edition_packages: set[str],
    base_packages: set[str],
    contract: dict,
    session_files: Iterable[str] | None = None,
    provenance_entry: dict | None = None,
    image_digest: str | None = None,
) -> dict:
    """Evaluate package count, session file, and core package checks for one edition."""
    desktop_spec = (contract.get("desktops") or {}).get(desktop)
    if desktop_spec is None:
        raise ValueError(f"unknown desktop {desktop!r} in parity contract")

    rules = contract.get("rules") or {}
    min_delta = int(rules.get("min_package_delta_above_base", 0))
    edition_count = len(edition_packages)
    base_count = len(base_packages)

    failures: list[str] = []
    unmeasured: list[str] = []

    # 1. Package count >= base image count (both non-empty).
    if base_count == 0 or edition_count == 0:
        count_status = "unmeasured"
        delta: int | None = None
        unmeasured.append("empty_package_database")
    else:
        delta = edition_count - base_count
        if delta >= min_delta:
            count_status = "pass"
        else:
            count_status = "fail"
            failures.append(
                f"package_count_below_base ({edition_count} < {base_count})"
            )

    # 2. Desktop session file present.
    matched_sessions: list[str] = []
    session_source = "none"
    provenance_digest: str | None = None
    digest_match: str | None = None
    if session_files is not None:
        session_source = "filesystem"
        matched_sessions = match_session_files(
            session_files, list(desktop_spec.get("session_globs") or [])
        )
        if matched_sessions:
            session_status = "pass"
        else:
            session_status = "fail"
            failures.append("missing_session_file")
    elif provenance_entry is not None:
        session_source = "desktop-contract-sweep"
        verdict_raw = provenance_entry.get("verdict")
        tested = provenance_entry.get("tested_digest") or {}
        if isinstance(tested, dict):
            provenance_digest = tested.get("amd64")
        if image_digest and provenance_digest:
            digest_match = "match" if image_digest == provenance_digest else "older-sweep"
        if verdict_raw == "pass":
            session_status = "pass"
        elif verdict_raw == "fail":
            session_status = "fail"
            failures.append("session_contract_failed")
        else:
            session_status = "unmeasured"
            unmeasured.append(f"session_{verdict_raw or 'untested'}")
    else:
        session_status = "unmeasured"
        unmeasured.append("no_session_evidence")

    # 3. Core desktop package set installed.
    core_components = desktop_spec.get("core_components") or {}
    satisfied_components: dict[str, list[str]] = {}
    missing_components: dict[str, list[str]] = {}
    if edition_count == 0:
        core_status = "unmeasured"
        unmeasured.append("no_edition_packages")
    else:
        for slot, per_pm in sorted(core_components.items()):
            candidates = list(per_pm.get(package_manager, per_pm.get("default") or []))
            present = sorted(name for name in candidates if name in edition_packages)
            if present:
                satisfied_components[slot] = present
            else:
                missing_components[slot] = candidates
        if missing_components:
            core_status = "fail"
            failures.append(
                "missing_core_packages:" + ",".join(sorted(missing_components))
            )
        else:
            core_status = "pass"

    if failures:
        verdict = "fail"
    elif unmeasured:
        verdict = "unmeasured"
    else:
        verdict = "pass"

    return {
        "cell": f"{variant}:{desktop}",
        "variant": variant,
        "desktop": desktop,
        "package_manager": package_manager,
        "verdict": verdict,
        "base_package_count": base_count,
        "edition_package_count": edition_count,
        "delta": delta,
        "checks": {
            "package_count": count_status,
            "session_file": session_status,
            "core_packages": core_status,
        },
        "session_source": session_source,
        "matched_sessions": matched_sessions,
        "image_digest": image_digest,
        "provenance_digest": provenance_digest,
        "digest_match": digest_match,
        "satisfied_components": satisfied_components,
        "missing_components": missing_components,
        "failures": failures,
        "unmeasured_reasons": unmeasured,
    }


def _http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _cached_bytes(
    key_material: str, cache: pathlib.Path | None, loader
) -> bytes:
    if cache is not None:
        digest = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:20]
        blob = cache / digest
        if blob.is_file():
            return blob.read_bytes()
    data = loader()
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:20]
        (cache / digest).write_bytes(data)
    return data


def ghcr_token(repo: str) -> str:
    raw = _http_get(f"{GHCR_TOKEN}?scope=repository:{repo}:pull&service=ghcr.io")
    return str(json.loads(raw.decode("utf-8"))["token"])


def resolve_published_ref(variant: str, tag: str, contract: dict) -> tuple[str, str]:
    """Return (repo_name, published_tag) for GHCR."""
    mapping = (contract.get("publish_mappings") or {}).get(variant) or {}
    repo_name = str(mapping.get("repo") or variant)
    suffix = str(mapping.get("tag_suffix") or "")
    if suffix and not tag.endswith(f"-{suffix}"):
        tag = f"{tag}-{suffix}"
    return repo_name, tag


def fetch_ghcr_packages(
    repo: str,
    tag: str,
    package_manager: str,
    token: str,
    cache: pathlib.Path | None = None,
) -> tuple[set[str], str | None]:
    """Fetch a published .packages ORAS artifact from GHCR."""
    artifact_tag = f"{tag}-linux-amd64.packages"

    def load_manifest() -> bytes:
        return _http_get(
            f"{GHCR_API}/{repo}/manifests/{artifact_tag}",
            headers={"Authorization": f"Bearer {token}", "Accept": OCI_MANIFEST_ACCEPT},
        )

    manifest = json.loads(
        _cached_bytes(f"manifest:{repo}:{artifact_tag}", cache, load_manifest).decode(
            "utf-8"
        )
    )
    layers = manifest.get("layers") or []
    if not layers:
        raise ValueError(f"{repo}:{artifact_tag}: manifest has no layers")
    layer_digest = str(layers[0]["digest"])
    image_digest = (manifest.get("annotations") or {}).get("io.tunaos.image.digest")

    def load_blob() -> bytes:
        return _http_get(
            f"{GHCR_API}/{repo}/blobs/{layer_digest}",
            headers={"Authorization": f"Bearer {token}"},
        )

    raw_text = _cached_bytes(f"blob:{repo}:{layer_digest}", cache, load_blob).decode(
        "utf-8", errors="replace"
    )
    return parse_package_list(raw_text.splitlines(), package_manager), image_digest


def load_provenance(
    provenance_json: pathlib.Path | None, tunaos_dir: pathlib.Path | None
) -> dict:
    if provenance_json is not None:
        return json.loads(provenance_json.read_text(encoding="utf-8"))
    if tunaos_dir is not None:
        return json.loads(
            (tunaos_dir / "docs" / "matrix-provenance.json").read_text(encoding="utf-8")
        )
    return json.loads(_http_get(DEFAULT_PROVENANCE_URL).decode("utf-8"))


def live_edition_roster(
    provenance: dict,
    contract: dict,
    managers: dict[str, str],
    only_variant: str | None = None,
    only_desktop: str | None = None,
) -> list[tuple[str, str]]:
    """Derive published (variant, desktop) pairs from matrix-provenance.json."""
    desktops = set(contract.get("desktops") or {})
    excluded_cells = contract.get("excluded_cells") or {}
    roster: list[tuple[str, str]] = []
    for cell in sorted((provenance.get("cells") or {}).keys()):
        if ":" not in cell:
            continue
        variant, flavor = cell.split(":", 1)
        if cell in excluded_cells:
            continue
        if flavor not in desktops or variant not in managers:
            continue
        if only_variant and variant != only_variant:
            continue
        if only_desktop and flavor != only_desktop:
            continue
        cell_data = provenance["cells"][cell]
        # Require either a builds=pass record or an explicit desktop sweep entry.
        if (
            (cell_data.get("builds") or {}).get("verdict") != "pass"
            and "desktop" not in cell_data
        ):
            continue
        roster.append((variant, flavor))
    return roster


def run_live_audit(
    *,
    contract: dict,
    factory: dict,
    provenance: dict,
    only_variant: str | None,
    only_desktop: str | None,
    cache: pathlib.Path | None,
) -> list[dict]:
    managers = variant_managers(factory, contract)
    roster = live_edition_roster(
        provenance, contract, managers, only_variant, only_desktop
    )
    if not roster:
        return []

    tokens: dict[str, str] = {}
    base_cache: dict[str, tuple[set[str] | None, str | None]] = {}

    def get_repo_token(repo: str) -> str:
        if repo not in tokens:
            tokens[repo] = ghcr_token(repo)
        return tokens[repo]

    # Prefetch unique bases once per variant.
    unique_variants = sorted({variant for variant, _ in roster})
    for variant in unique_variants:
        repo_name, base_tag = resolve_published_ref(variant, "base", contract)
        repo = f"tuna-os/{repo_name}"
        try:
            tok = get_repo_token(repo)
            pkgs, _ = fetch_ghcr_packages(repo, base_tag, managers[variant], tok, cache)
            base_cache[variant] = (pkgs, None)
        except Exception as exc:  # noqa: BLE001
            base_cache[variant] = (None, f"{type(exc).__name__}: {exc}")

    def audit_one(item: tuple[str, str]) -> dict:
        variant, desktop = item
        pm = managers[variant]
        base_pkgs, base_err = base_cache[variant]
        if base_pkgs is None:
            return {
                "cell": f"{variant}:{desktop}",
                "variant": variant,
                "desktop": desktop,
                "package_manager": pm,
                "verdict": "unmeasured",
                "base_package_count": 0,
                "edition_package_count": 0,
                "delta": None,
                "checks": {
                    "package_count": "unmeasured",
                    "session_file": "unmeasured",
                    "core_packages": "unmeasured",
                },
                "failures": [],
                "unmeasured_reasons": [f"base_fetch_failed: {base_err}"],
                "missing_components": {},
            }
        repo_name, de_tag = resolve_published_ref(variant, desktop, contract)
        repo = f"tuna-os/{repo_name}"
        try:
            tok = get_repo_token(repo)
            ed_pkgs, img_digest = fetch_ghcr_packages(repo, de_tag, pm, tok, cache)
        except Exception as exc:  # noqa: BLE001
            return {
                "cell": f"{variant}:{desktop}",
                "variant": variant,
                "desktop": desktop,
                "package_manager": pm,
                "verdict": "unmeasured",
                "base_package_count": len(base_pkgs),
                "edition_package_count": 0,
                "delta": None,
                "checks": {
                    "package_count": "unmeasured",
                    "session_file": "unmeasured",
                    "core_packages": "unmeasured",
                },
                "failures": [],
                "unmeasured_reasons": [
                    f"edition_fetch_failed: {type(exc).__name__}: {exc}"
                ],
                "missing_components": {},
            }
        prov_entry = (provenance.get("cells") or {}).get(f"{variant}:{desktop}", {}).get(
            "desktop"
        )
        return evaluate_edition(
            variant=variant,
            desktop=desktop,
            package_manager=pm,
            edition_packages=ed_pkgs,
            base_packages=base_pkgs,
            contract=contract,
            provenance_entry=prov_entry,
            image_digest=img_digest,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(audit_one, roster))


def render_markdown(report: dict) -> str:
    """Render a concise Markdown parity table and breakdown."""
    summary = report["summary"]
    lines = [
        "# Desktop parity gate report",
        "",
        f"Measured at `{report['measured_at']}` (enforcement: `{report['enforcement']}`).",
        "",
        f"- Total editions: **{summary['total']}**",
        f"- Passed: **{summary['passed']}**",
        f"- Failed: **{summary['failed']}**",
        f"- Unmeasured: **{summary['unmeasured']}**",
        "",
        "| Edition | PM | Base | Edition | Delta | Count | Session | Core Pkgs | Verdict |",
        "|---|---|---:|---:|---:|---|---|---|---|",
    ]
    for row in report["editions"]:
        delta = (
            f"{row['delta']:+d}" if isinstance(row.get("delta"), int) else "—"
        )
        checks = row["checks"]
        lines.append(
            f"| `{row['cell']}` | {row['package_manager']} | "
            f"{row['base_package_count']} | {row['edition_package_count']} | {delta} | "
            f"{checks['package_count']} | {checks['session_file']} | "
            f"{checks['core_packages']} | {row['verdict']} |"
        )
    failing = [row for row in report["editions"] if row["verdict"] == "fail"]
    if failing:
        lines += ["", "## Failures", ""]
        for row in failing:
            lines.append(f"- `{row['cell']}`: {'; '.join(row['failures'])}")
    return "\n".join(lines) + "\n"


def summarize(results: list[dict]) -> dict[str, int]:
    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["verdict"] == "pass"),
        "failed": sum(1 for r in results if r["verdict"] == "fail"),
        "unmeasured": sum(1 for r in results if r["verdict"] == "unmeasured"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--contract", type=pathlib.Path, default=DEFAULT_CONTRACT,
        help="path to manifests/desktop-parity.yaml",
    )
    parser.add_argument(
        "--factory", type=pathlib.Path, default=DEFAULT_FACTORY,
        help="path to manifests/package-factory.yaml",
    )
    parser.add_argument(
        "--check-structure", action="store_true",
        help="validate manifests/desktop-parity.yaml offline and exit",
    )
    parser.add_argument(
        "--live", action="store_true",
        help="audit published editions on GHCR using .packages artifacts",
    )
    parser.add_argument("--variant", help="variant id (e.g. marlin, yellowfin)")
    parser.add_argument("--desktop", help="desktop flavor (e.g. kde, gnome)")
    parser.add_argument(
        "--packages-file", type=pathlib.Path,
        help="file with edition installed package names (one per line)",
    )
    parser.add_argument(
        "--base-packages-file", type=pathlib.Path,
        help="file with base image installed package names (one per line)",
    )
    parser.add_argument(
        "--image-root", type=pathlib.Path,
        help="extracted image root to scan session files and packages.json",
    )
    parser.add_argument(
        "--session-files", type=pathlib.Path,
        help="file listing in-image file paths (one per line) for session check",
    )
    parser.add_argument(
        "--provenance-json", type=pathlib.Path,
        help="local matrix-provenance.json path (overrides raw GitHub fetch)",
    )
    parser.add_argument(
        "--tunaos-dir", type=pathlib.Path,
        help="local tunaOS checkout path (reads docs/matrix-provenance.json)",
    )
    parser.add_argument(
        "--cache", type=pathlib.Path, default=pathlib.Path(".cache/desktop-parity"),
        help="cache directory for GHCR manifests and blobs",
    )
    parser.add_argument(
        "--mode", choices=("contract", "report-only", "blocking"), default="contract",
        help="override enforcement mode (default: read from contract)",
    )
    parser.add_argument("--report-json", type=pathlib.Path, help="write JSON report")
    parser.add_argument("--report-md", type=pathlib.Path, help="write Markdown report")
    parser.add_argument("--summary", type=pathlib.Path, help="append Markdown summary")
    parser.add_argument(
        "--github-annotations", action="store_true",
        help="emit GitHub Actions ::warning::/::error:: annotations for failures",
    )
    args = parser.parse_args(argv)

    contract = load_yaml(args.contract)
    factory = load_factory(args.factory)
    errors = validate_contract_structure(contract, factory)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 2
    if args.check_structure:
        print(
            f"desktop parity contract valid ({len(contract['desktops'])} desktops, "
            f"enforcement={contract['enforcement']})"
        )
        return 0

    enforcement = (
        contract["enforcement"] if args.mode == "contract" else args.mode
    )
    managers = variant_managers(factory, contract)

    if args.live:
        try:
            provenance = load_provenance(args.provenance_json, args.tunaos_dir)
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR: could not load provenance: {exc}", file=sys.stderr)
            return 2
        results = run_live_audit(
            contract=contract,
            factory=factory,
            provenance=provenance,
            only_variant=args.variant,
            only_desktop=args.desktop,
            cache=args.cache,
        )
        measured = sum(1 for r in results if r["verdict"] != "unmeasured")
        if measured == 0:
            print(
                "ERROR: desktop parity audit measured zero editions; "
                "failing rather than reporting a clean sweep",
                file=sys.stderr,
            )
            return 2
    else:
        if not args.variant or not args.desktop:
            parser.error("single-edition mode requires --variant and --desktop (or use --live)")
        if args.variant not in managers:
            print(f"ERROR: unknown variant {args.variant!r}", file=sys.stderr)
            return 2
        pm = managers[args.variant]

        if args.packages_file:
            ed_pkgs = parse_package_list(
                args.packages_file.read_text(encoding="utf-8").splitlines(), pm
            )
        elif args.image_root and (
            args.image_root / "usr/share/tunaos/packages.json"
        ).is_file():
            ed_pkgs = read_packages_json(
                args.image_root / "usr/share/tunaos/packages.json", pm
            )
        else:
            parser.error(
                "single-edition mode requires --packages-file or an --image-root "
                "containing usr/share/tunaos/packages.json"
            )

        if not args.base_packages_file:
            parser.error("single-edition mode requires --base-packages-file")
        base_pkgs = parse_package_list(
            args.base_packages_file.read_text(encoding="utf-8").splitlines(), pm
        )

        session_files: list[str] | None = None
        prov_entry: dict | None = None
        if args.session_files:
            session_files = args.session_files.read_text(encoding="utf-8").splitlines()
        elif args.image_root:
            session_files = collect_image_session_files(args.image_root)
        elif args.provenance_json or args.tunaos_dir:
            provenance = load_provenance(args.provenance_json, args.tunaos_dir)
            prov_entry = (
                (provenance.get("cells") or {})
                .get(f"{args.variant}:{args.desktop}", {})
                .get("desktop")
            )

        results = [
            evaluate_edition(
                variant=args.variant,
                desktop=args.desktop,
                package_manager=pm,
                edition_packages=ed_pkgs,
                base_packages=base_pkgs,
                contract=contract,
                session_files=session_files,
                provenance_entry=prov_entry,
            )
        ]

    report = {
        "schema": 1,
        "issue": "https://github.com/tuna-os/tunaos-packages/issues/822",
        "measured_at": datetime.datetime.now(datetime.UTC).isoformat(),
        "enforcement": enforcement,
        "summary": summarize(results),
        "failing_editions": {
            r["cell"]: r["failures"] for r in results if r["verdict"] == "fail"
        },
        "unmeasured_editions": {
            r["cell"]: r["unmeasured_reasons"]
            for r in results
            if r["verdict"] == "unmeasured"
        },
        "editions": results,
    }
    markdown = render_markdown(report)
    print(markdown, end="")

    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    if args.report_md:
        args.report_md.parent.mkdir(parents=True, exist_ok=True)
        args.report_md.write_text(markdown, encoding="utf-8")
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(markdown)

    failing = [r for r in results if r["verdict"] == "fail"]
    if args.github_annotations:
        level = "error" if enforcement == "blocking" else "warning"
        for row in failing:
            print(
                f"::{level} title=desktop parity {row['cell']}::"
                f"{'; '.join(row['failures'])}",
                file=sys.stderr,
            )

    if failing and enforcement == "blocking":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
