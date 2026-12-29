#!/usr/bin/env python3
"""Report workflow jobs with a missing, invalid or oversized timeout-minutes."""

import argparse
import math
import sys
from collections.abc import Iterator
from pathlib import Path

import yaml


def _iter_non_reusable_jobs(root: Path) -> Iterator[tuple[Path, str, dict]]:
    workflows_dir = root / ".github" / "workflows"
    workflows = sorted((*workflows_dir.glob("*.yml"), *workflows_dir.glob("*.yaml")))
    if not workflows:
        raise FileNotFoundError(f"no workflow YAML files found in {workflows_dir}")

    for path in workflows:
        workflow = yaml.safe_load(path.read_text())
        if not isinstance(workflow, dict):
            raise ValueError(f"{path}: workflow must be a mapping")
        jobs = workflow.get("jobs")
        if not isinstance(jobs, dict):
            raise ValueError(f"{path}: jobs must be a mapping")
        for name, job in jobs.items():
            if not isinstance(job, dict):
                raise ValueError(f"{path}: job {name!r} must be a mapping")
            if "uses" not in job:
                yield path, name, job


# Jobs justified above --max (default 60), as "workflow::job": ceiling.
JUSTIFIED_CEILINGS = {
    # Grandfathered pre-existing >60m cap (4.5h CHAIN_BUDGET_SECONDS); pending p95 tuning (#1360).
    ".github/workflows/alma-recipe-chain-ci.yml::native": 360,
    # Workflow cites 360m factory ceiling (run 32652552159); pending p95 tuning (#1360).
    ".github/workflows/backport-deb-chain.yml::chain": 360,
    # Grandfathered pre-existing >60m cap (GHCR prefix publish); pending p95 tuning (#1360).
    ".github/workflows/build-chain-fanout.yml::publish": 120,
    # Grandfathered pre-existing >60m cap (concurrent band-shard RPMs); pending p95 tuning (#1360).
    ".github/workflows/chain-band.yml::shard": 300,
    # Workflow pins 360m on hosted & AWS paths (#480 partial resume); pending p95 tuning (#1360).
    ".github/workflows/package-factory-cell.yml::build": 360,
    # Workflow cites #821 6h limit for Hummingbird fan-out (#1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::shared": 360,
    # Workflow cites #821 6h limit for Hummingbird fan-out (#1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::owners": 360,
    # Grandfathered pre-existing >60m cap (fan-out collector, #1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::collect": 360,
    # Self-hosted AWS pool has no 6h limit; workflow documents 360/660 split (run 46895998535).
    ".github/workflows/publish-build-chain-rpms.yml::build": 660,
    # Workflow cites run 51010366112 (~50m for 23 GB OCI upload); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::publish": 120,
    # Grandfathered pre-existing >60m cap (immutable ORAS publish); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::publish-oras": 180,
    # Grandfathered pre-existing >60m cap (ORAS seed bootstrap); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::bootstrap-oras": 180,
    # Grandfathered pre-existing >60m cap (OCI candidate rehearsal); pending p95 tuning (#1360).
    ".github/workflows/publish-oci-candidate.yml::candidate": 120,
    # Grandfathered pre-existing >60m cap (Arch package publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-arch.yml::build": 180,
    # Grandfathered pre-existing >60m cap (Gentoo gpkg publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-gentoo.yml::build": 240,
    # Grandfathered pre-existing >60m cap (Tideforge RPM publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-rpms.yml::build": 180,
    # Grandfathered pre-existing >60m cap (reproducibility rebuilds); pending p95 tuning (#1360).
    ".github/workflows/reproducibility-verifier.yml::rebuild": 180,
    # Grandfathered pre-existing >60m cap (upstream drift remeasure); pending p95 tuning (#1360).
    ".github/workflows/upstream-drift.yml::remeasure": 90,
    # Grandfathered pre-existing >60m cap (Wolfi OCI publish; run 47040056100); p95 TBD (#1360).
    ".github/workflows/wolfi-publish.yml::publish": 360,
    # Workflow cites 300m limit for KF6/Qt melange builds (#1123); pending p95 tuning (#1360).
    ".github/workflows/wolfi-recipes.yml::build": 300,
}


class _NumberLit:
    def __init__(self, value: float) -> None:
        self.value = value


class _ParenExpr:
    def __init__(self, inner: _Expr) -> None:
        self.inner = inner


class _AndExpr:
    def __init__(self, left: _Expr, right: _Expr) -> None:
        self.left = left
        self.right = right


class _OrExpr:
    def __init__(self, left: _Expr, right: _Expr) -> None:
        self.left = left
        self.right = right


class _OtherExpr:
    pass


_Expr = _NumberLit | _ParenExpr | _AndExpr | _OrExpr | _OtherExpr
_TWO_CHAR_OPS = ("&&", "||", "==", "!=", "<=", ">=")
_ONE_CHAR_OPS = frozenset("!<>()[].*,")
_KEYWORDS = frozenset({"true", "false", "null"})


class _ParseError(Exception):
    pass


def _skip_string(text: str, start: int) -> int | None:
    """Return the index after a single-quoted GitHub Actions string, or None if unclosed."""
    i = start + 1
    n = len(text)
    while i < n:
        if text[i] == "'":
            if i + 1 < n and text[i + 1] == "'":
                i += 2
                continue
            return i + 1
        i += 1
    return None


def _extract_single_expression(text: str) -> str | None:
    """Return the inner body of a standalone `${{ ... }}` expression, or None."""
    stripped = text.strip()
    if not stripped.startswith("${{"):
        return None
    i = 3
    n = len(stripped)
    while i < n:
        if stripped[i] == "'":
            end = _skip_string(stripped, i)
            if end is None:
                return None
            i = end
        elif stripped.startswith("}}", i):
            return stripped[3:i] if i + 2 == n else None
        else:
            i += 1
    return None


def _tokenize_expression(expr: str) -> list[tuple[str, str]] | None:
    """Tokenize a GitHub Actions expression, rejecting hex, scientific, and negative literals."""
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch.isspace():
            i += 1
        elif ch == "'":
            end = _skip_string(expr, i)
            if end is None:
                return None
            tokens.append(("STRING", expr[i:end]))
            i = end
        elif expr[i : i + 2] in _TWO_CHAR_OPS:
            tokens.append(("OP", expr[i : i + 2]))
            i += 2
        elif ch in _ONE_CHAR_OPS:
            tokens.append(("OP", ch))
            i += 1
        elif ch.isalpha() or ch == "_":
            start = i
            while i < n and (expr[i].isalnum() or expr[i] in "_-"):
                i += 1
            tokens.append(("IDENT", expr[start:i]))
        elif ch.isdigit():
            if ch == "0" and i + 1 < n and expr[i + 1] in "xX":
                return None
            start = i
            while i < n and expr[i].isdigit():
                i += 1
            if i < n and expr[i] == ".":
                if i + 1 >= n or not expr[i + 1].isdigit():
                    return None
                i += 1
                while i < n and expr[i].isdigit():
                    i += 1
            if i < n and (expr[i].isalpha() or expr[i] in "_."):
                return None
            tokens.append(("NUMBER", expr[start:i]))
        else:
            return None
    return tokens


class _ExprParser:
    """Recursive-descent parser for GitHub Actions expressions."""

    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = tokens
        self.pos = 0

    def _peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _consume(self, kind: str | None = None, val: str | None = None) -> tuple[str, str]:
        tok = self._peek()
        if (
            tok is None
            or (kind is not None and tok[0] != kind)
            or (val is not None and tok[1] != val)
        ):
            raise _ParseError()
        self.pos += 1
        return tok

    def parse(self) -> _Expr:
        node = self._parse_or()
        if self._peek() is not None:
            raise _ParseError()
        return node

    def _parse_or(self) -> _Expr:
        node = self._parse_and()
        while self._peek() == ("OP", "||"):
            self._consume()
            node = _OrExpr(node, self._parse_and())
        return node

    def _parse_and(self) -> _Expr:
        node = self._parse_eq()
        while self._peek() == ("OP", "&&"):
            self._consume()
            node = _AndExpr(node, self._parse_eq())
        return node

    def _parse_eq(self) -> _Expr:
        node = self._parse_cmp()
        while (tok := self._peek()) is not None and tok[0] == "OP" and tok[1] in ("==", "!="):
            self._consume()
            self._parse_cmp()
            node = _OtherExpr()
        return node

    def _parse_cmp(self) -> _Expr:
        node = self._parse_unary()
        while (tok := self._peek()) is not None and tok in (
            ("OP", "<"),
            ("OP", "<="),
            ("OP", ">"),
            ("OP", ">="),
        ):
            self._consume()
            self._parse_unary()
            node = _OtherExpr()
        return node

    def _parse_unary(self) -> _Expr:
        if self._peek() == ("OP", "!"):
            self._consume()
            self._parse_unary()
            return _OtherExpr()
        return self._parse_postfix()

    def _parse_postfix(self) -> _Expr:
        node = self._parse_primary()
        while (tok := self._peek()) is not None:
            if tok == ("OP", "."):
                self._consume()
                nxt = self._peek()
                if nxt is None or (nxt[0] != "IDENT" and nxt != ("OP", "*")):
                    raise _ParseError()
                self._consume()
                node = _OtherExpr()
            elif tok == ("OP", "["):
                self._consume()
                self._parse_or()
                self._consume("OP", "]")
                node = _OtherExpr()
            else:
                break
        return node

    def _parse_primary(self) -> _Expr:
        tok = self._peek()
        if tok is None:
            raise _ParseError()
        kind, val = tok
        if kind == "NUMBER":
            self._consume()
            return _NumberLit(float(val))
        if kind == "STRING":
            self._consume()
            return _OtherExpr()
        if kind == "IDENT":
            self._consume()
            if self._peek() == ("OP", "("):
                if val.lower() in _KEYWORDS:
                    raise _ParseError()
                self._consume()
                if self._peek() != ("OP", ")"):
                    self._parse_or()
                    while self._peek() == ("OP", ","):
                        self._consume()
                        self._parse_or()
                self._consume("OP", ")")
            return _OtherExpr()
        if tok == ("OP", "("):
            self._consume()
            inner = self._parse_or()
            self._consume("OP", ")")
            return _ParenExpr(inner)
        raise _ParseError()


def _eval_literal_branches(node: _Expr) -> tuple[list[float], bool] | None:
    """Return (possible positive literal values, can_be_falsy), or None if unverifiable."""
    if isinstance(node, _NumberLit):
        if not math.isfinite(node.value) or node.value <= 0:
            return None
        return [node.value], False
    if isinstance(node, _ParenExpr):
        return _eval_literal_branches(node.inner)
    if isinstance(node, _AndExpr):
        right_res = _eval_literal_branches(node.right)
        if right_res is None:
            return None
        right_vals, _ = right_res
        return right_vals, True
    if isinstance(node, _OrExpr):
        left_res = _eval_literal_branches(node.left)
        right_res = _eval_literal_branches(node.right)
        if left_res is None or right_res is None:
            return None
        left_vals, left_can_be_falsy = left_res
        right_vals, right_can_be_falsy = right_res
        return left_vals + right_vals, left_can_be_falsy and right_can_be_falsy
    return None


def _timeout_values(timeout: object) -> list[float] | None:
    """Return the minutes a non-None timeout-minutes value can take.

    A number or numeric string gives one value. A GitHub Actions expression
    (${{ ... }}) returns every numeric literal branch when every branch that
    can be returned is a positive finite decimal literal (for example
    `cond && 360 || 660`). Returns None when the value is not a verifiable
    cap: booleans, non-numeric strings, NaN/inf, zero, negatives, string
    interpolation around `${{ ... }}`, or expressions with unverifiable
    non-literal branches or malformed/hex/scientific/negative literals.
    """
    if isinstance(timeout, bool):
        return None
    if isinstance(timeout, str) and ("${{" in timeout or "}}" in timeout):
        expr = _extract_single_expression(timeout)
        if expr is None:
            return None
        tokens = _tokenize_expression(expr)
        if not tokens:
            return None
        try:
            ast = _ExprParser(tokens).parse()
        except _ParseError:
            return None
        res = _eval_literal_branches(ast)
        if res is None:
            return None
        values, can_be_falsy = res
        if can_be_falsy or not values:
            return None
        return values
    if isinstance(timeout, str):
        if "_" in timeout:
            return None
        try:
            value = float(timeout.strip())
        except ValueError:
            return None
    elif isinstance(timeout, (int, float)):
        value = float(timeout)
    else:
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return [value]


def audit_timeouts(
    root: Path, max_minutes: int = 60
) -> tuple[
    list[tuple[Path, str]],
    list[tuple[Path, str, object]],
    list[tuple[Path, str, object]],
]:
    missing: list[tuple[Path, str]] = []
    oversized: list[tuple[Path, str, object]] = []
    invalid: list[tuple[Path, str, object]] = []
    for path, name, job in _iter_non_reusable_jobs(root):
        timeout = job.get("timeout-minutes")
        if timeout is None:
            missing.append((path, name))
            continue
        values = _timeout_values(timeout)
        if values is None or any(v <= 0 for v in values):
            invalid.append((path, name, timeout))
            continue
        limit = max(max_minutes, JUSTIFIED_CEILINGS.get(f"{path.relative_to(root)}::{name}", 0))
        if any(v > limit for v in values):
            oversized.append((path, name, timeout))
    return missing, oversized, invalid


def find_jobs_without_timeouts(root: Path) -> list[tuple[Path, str]]:
    missing, _, _ = audit_timeouts(root)
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("."),
        help="repository checkout to audit (default: current directory)",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=60,
        help="maximum allowed numeric timeout-minutes (default: 60)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero when jobs are missing timeouts, invalid, or exceed --max",
    )
    args = parser.parse_args()
    root = args.dir.resolve()

    try:
        missing, oversized, invalid = audit_timeouts(root, args.max)
    except (OSError, yaml.YAMLError, ValueError) as error:
        print(f"timeout audit: {error}", file=sys.stderr)
        return 2

    if missing:
        print(f"timeout audit: {len(missing)} non-reusable job(s) lack timeout-minutes:")
        for path, job in missing:
            print(f"  {path.relative_to(root)}::{job}")
    if oversized:
        print(
            f"timeout audit: {len(oversized)} non-reusable job(s) "
            f"exceed --max {args.max} timeout-minutes:"
        )
        for path, job, timeout in oversized:
            print(f"  {path.relative_to(root)}::{job} ({timeout})")
    if invalid:
        print(
            f"timeout audit: {len(invalid)} non-reusable job(s) "
            "have an unusable timeout-minutes "
            "(boolean, non-numeric, zero, negative or unverifiable expression):"
        )
        for path, job, timeout in invalid:
            print(f"  {path.relative_to(root)}::{job} ({timeout!r})")
    if not missing and not oversized and not invalid:
        print(f"timeout audit: all non-reusable jobs declare timeout-minutes (max {args.max}m)")
    return 1 if args.check and (missing or oversized or invalid) else 0


if __name__ == "__main__":
    raise SystemExit(main())
