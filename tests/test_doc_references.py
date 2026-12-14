"""Relative-link and doc-path resolver for changed Markdown.

Ruling on tuna-os/tromso#467, item (3) (tracked in tuna-os/tunaos-packages#799).
Only the ``*.md`` files that the change modifies against the PR base
(``git diff --name-only <base>...HEAD -- '*.md'``) are checked, so existing
debt in untouched files does not fail unrelated PRs.

Check 1: each relative Markdown link ``[text](path)`` or
         ``[text](path#anchor)`` resolves from the directory of the file
         that holds it.
Check 2: each backticked token that starts with a top-level entry of this
         repository (for example ``scripts/foo.sh``) resolves from the
         repository root. A pytest node id (``tests/test_x.py::test_y``)
         resolves when the file defines ``test_y``.

Exceptions go in ``tests/doc_references_allowlist.txt``, each with a one-line
reason. The only network call is in CI: a shallow checkout fetches the parent
commit to reach the PR base.

Run standalone (for a Markdown-only change)::

    python3 tests/test_doc_references.py [--base upstream/main]

Environment: ``DOC_REFS_BASE`` names the base ref for the pytest run.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

REPO = Path(__file__).resolve().parent.parent
ALLOWLIST = Path(__file__).resolve().parent / "doc_references_allowlist.txt"

LINK_RE = re.compile(
    r"(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)"
    r"|!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)"
)
TICK_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
LINENO_RE = re.compile(r":\d+(?:-\d+)?$")
PLACEHOLDER_CHARS = set("<>{}$*?|\\ ~=,;()[]\"'")
IGNORED_TOPS = frozenset({".git", ".test-deps", ".pytest_cache", ".cache"})


def load_allowlist(path: Path = ALLOWLIST) -> list[tuple[str, str]]:
    """Return (markdown-file-or-*, reference) pairs. Each entry needs a reason."""
    entries: list[tuple[str, str]] = []
    if not path.is_file():
        return entries
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("::")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(
                f"{path}:{lineno}: expected '<file|*> :: <reference> :: <reason>'"
            )
        entries.append((parts[0], parts[1]))
    return entries


def _allowed(allow: list[tuple[str, str]] | set[tuple[str, str]], rel_md: str, ref: str) -> bool:
    norm = ref.rstrip("/")
    return any(
        f in ("*", rel_md) and (r == ref or r.rstrip("/") == norm)
        for f, r in allow
    )


def _strip_fences(text: str):
    """Yield (lineno, line) pairs outside fenced code blocks."""
    fence: tuple[str, int] | None = None
    for lineno, line in enumerate(text.splitlines(), 1):
        match = FENCE_RE.match(line)
        if match:
            marker, rest = match.group(1), match.group(2)
            if fence is None:
                fence = (marker[0], len(marker))
                continue
            if marker[0] == fence[0] and len(marker) >= fence[1] and not rest.strip():
                fence = None
                continue
        if fence is None:
            yield lineno, line


def check_file(
    md: Path,
    root: Path,
    allow: list[tuple[str, str]] | set[tuple[str, str]] = (),
) -> list[str]:
    """Return 'file:line: message' strings for unresolved references."""
    root = root.resolve()
    md_resolved = md.resolve()
    rel_md = md_resolved.relative_to(root).as_posix()
    tops = {p.name for p in root.iterdir() if p.name not in IGNORED_TOPS}
    errors: list[str] = []

    for lineno, line in _strip_fences(md_resolved.read_text(encoding="utf-8", errors="replace")):
        for match in TICK_RE.finditer(line):
            raw_tok = match.group(1).strip().rstrip(".,:;")
            tok = LINENO_RE.sub("", raw_tok).split("#", 1)[0]
            if "/" not in tok or tok.startswith(("/", "./", "../")):
                continue
            if URL_RE.match(tok) or set(tok) & PLACEHOLDER_CHARS:
                continue
            top = tok.split("/", 1)[0]
            if top not in tops:
                continue
            if _allowed(allow, rel_md, tok):
                continue
            path_part, _, node = tok.partition("::")
            target_path = root / path_part
            if not target_path.exists():
                errors.append(f"{rel_md}:{lineno}: missing path `{tok}`")
            elif node and path_part.endswith(".py"):
                name = re.split(r"[:\[]", node, maxsplit=1)[0]
                src = target_path.read_text(encoding="utf-8", errors="replace")
                pattern = rf"^\s*(?:async\s+)?(?:def|class)\s+{re.escape(name)}\b"
                if not re.search(pattern, src, re.MULTILINE):
                    errors.append(f"{rel_md}:{lineno}: missing test `{tok}`")

        no_code = TICK_RE.sub("", line)
        for match in LINK_RE.finditer(no_code):
            target = match.group(1) or match.group(2)
            if target.startswith("#") or target.startswith("//") or URL_RE.match(target):
                continue
            path = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not path:
                continue
            base = root if path.startswith("/") else md_resolved.parent
            resolved = base / path.lstrip("/")
            if not resolved.exists() and not (
                _allowed(allow, rel_md, target) or _allowed(allow, rel_md, path)
            ):
                errors.append(f"{rel_md}:{lineno}: broken link ({target})")
    return errors


def _git(*args: str, root: Path = REPO) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
    )


def _git_ok(*args: str, root: Path = REPO) -> bool:
    return _git(*args, root=root).returncode == 0


def changed_markdown(base: str, root: Path = REPO) -> list[Path]:
    """Return existing *.md files modified relative to base, plus local edits."""
    committed = _git(
        "diff", "--name-only", "--diff-filter=d", f"{base}...HEAD", "--", "*.md",
        root=root,
    )
    if committed.returncode != 0:
        raise RuntimeError(f"git diff against {base} failed: {committed.stderr.strip()}")
    names = set(committed.stdout.splitlines())
    names |= set(
        _git("diff", "--name-only", "--diff-filter=d", "HEAD", "--", "*.md", root=root)
        .stdout.splitlines()
    )
    names |= set(
        _git("ls-files", "--others", "--exclude-standard", "--", "*.md", root=root)
        .stdout.splitlines()
    )
    paths: list[Path] = []
    for name in sorted(names):
        if not name:
            continue
        candidate = root / name
        if candidate.is_file():
            paths.append(candidate)
    return paths


def run(base: str, root: Path = REPO, allowlist_path: Path = ALLOWLIST) -> list[str]:
    """Check all changed *.md files against base and return error messages."""
    allow = load_allowlist(allowlist_path)
    errors: list[str] = []
    for md in changed_markdown(base, root=root):
        errors.extend(check_file(md, root, allow))
    return errors


def _ci_first_parent(root: Path = REPO) -> str | None:
    """Return ``HEAD^1``, deepening a shallow CI checkout by one commit if needed."""
    if _git_ok("rev-parse", "--verify", "-q", "HEAD^1^{commit}", root=root):
        return "HEAD^1"
    head = _git("rev-parse", "HEAD", root=root).stdout.strip()
    if head and _git_ok("fetch", "--no-tags", "--quiet", "--depth=2", "origin", head, root=root):
        if _git_ok("rev-parse", "--verify", "-q", "HEAD^1^{commit}", root=root):
            return "HEAD^1"
    github_ref = os.environ.get("GITHUB_REF")
    if github_ref and _git_ok(
        "fetch", "--no-tags", "--quiet", "--depth=2", "origin", github_ref, root=root
    ):
        if _git_ok("rev-parse", "--verify", "-q", "HEAD^1^{commit}", root=root):
            return "HEAD^1"
    return None


def _resolve_base(root: Path = REPO) -> str | None:
    explicit = os.environ.get("DOC_REFS_BASE")
    candidates = [explicit] if explicit else ["upstream/main", "origin/main"]
    for cand in candidates:
        if _git_ok("rev-parse", "--verify", "-q", f"{cand}^{{commit}}", root=root):
            return cand
    if os.environ.get("CI"):
        return _ci_first_parent(root=root)
    if _git_ok("rev-parse", "--verify", "-q", "main^{commit}", root=root):
        return "main"
    return None


# --- self-test -------------------------------------------------------------


def _make_tree(tmp_path: Path, body: str) -> Path:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "real.sh").write_text("#!/usr/bin/bash\n", encoding="utf-8")
    (tmp_path / "scripts" / "other.py").write_text(
        "def test_here():\n    pass\n\n\n"
        "class TestSuite:\n    def test_method(self):\n        pass\n",
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "other.md").write_text("# Other\n", encoding="utf-8")
    doc = tmp_path / "docs" / "page.md"
    doc.write_text(body, encoding="utf-8")
    return doc


def test_resolver_fails_on_broken_link_and_missing_path(tmp_path: Path):
    """Fixture that must fail: broken relative link, missing path, missing test."""
    doc = _make_tree(
        tmp_path,
        (
            "# Broken\n"
            "See [gone](missing.md#sec).\n"
            "Run `scripts/nope.sh`.\n"
            "Node `scripts/other.py::test_here` and `scripts/other.py::test_gone`.\n"
        ),
    )
    errors = check_file(doc, tmp_path)
    assert len(errors) == 3, errors
    assert "docs/page.md:2: broken link (missing.md#sec)" in errors
    assert "docs/page.md:3: missing path `scripts/nope.sh`" in errors
    assert "docs/page.md:4: missing test `scripts/other.py::test_gone`" in errors


def test_resolver_passes_on_good_references(tmp_path: Path):
    """Fixture that must pass: valid links, paths, URLs, anchors, and fenced blocks."""
    doc = _make_tree(
        tmp_path,
        (
            "# Good\n"
            "[ok](other.md#top) [web](https://example.org/x) "
            "[mail](mailto:dev@example.org) [anchor](#here)\n"
            "Run `scripts/real.sh`, `scripts/real.sh:12-15`, or `scripts/*.sh`.\n"
            "Tests `scripts/other.py::test_here` and `scripts/other.py::TestSuite::test_method`.\n"
            "`not_a_top_dir/file.sh` is ignored.\n"
            "```markdown\n"
            "[ignored](nothing.md) `scripts/ignored.sh`\n"
            "```\n"
        ),
    )
    assert check_file(doc, tmp_path) == []


def test_allowlist_suppresses_with_reason(tmp_path: Path):
    """Allowlisted file-specific and wildcard references do not fail."""
    doc = _make_tree(
        tmp_path,
        (
            "See [generated](build.md) and `scripts/generated/`.\n"
            "Also `scripts/other-runtime.sh`.\n"
        ),
    )
    allow = [
        ("docs/page.md", "build.md"),
        ("*", "scripts/generated"),
        ("*", "scripts/other-runtime.sh"),
    ]
    assert check_file(doc, tmp_path, allow) == []


def test_allowlist_entries_have_reasons(tmp_path: Path):
    """Every repo allowlist entry must carry a non-empty reason."""
    entries = load_allowlist()
    assert entries, "tests/doc_references_allowlist.txt should document allowlisted exceptions"
    bad = tmp_path / "allow.txt"
    bad.write_text("docs/a.md :: scripts/missing.sh\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_allowlist(bad)


def test_only_changed_markdown_is_checked(tmp_path: Path):
    """Only changed *.md files are checked; pre-existing debt in untouched docs is ignored."""
    def git(*args: str) -> None:
        subprocess.run(
            [
                "git",
                "-C",
                str(tmp_path),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                *args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )

    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "real.sh").write_text("#!/usr/bin/bash\n", encoding="utf-8")
    (tmp_path / "debt.md").write_text(
        "Stale [old](gone.md) and `scripts/old.sh`.\n", encoding="utf-8"
    )
    (tmp_path / "good.md").write_text("Initial.\n", encoding="utf-8")
    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "base")
    git("checkout", "-b", "feature")

    (tmp_path / "good.md").write_text("Now points to `scripts/real.sh`.\n", encoding="utf-8")
    git("add", "good.md")
    git("commit", "-m", "update good.md")
    assert run("main", root=tmp_path, allowlist_path=tmp_path / "none.txt") == []

    (tmp_path / "bad.md").write_text("Broken [link](missing.md).\n", encoding="utf-8")
    git("add", "bad.md")
    git("commit", "-m", "add bad.md")
    errors = run("main", root=tmp_path, allowlist_path=tmp_path / "none.txt")
    assert errors == ["bad.md:1: broken link (missing.md)"]


def test_changed_markdown_resolves_references():
    """Changed Markdown files against the PR base have no unresolved references."""
    base = _resolve_base()
    if base is None:
        if os.environ.get("CI"):
            pytest.fail("no base ref to diff against in CI")
        pytest.skip("no base ref (set DOC_REFS_BASE) to find changed Markdown")
    errors = run(base)
    assert not errors, (
        "Stale Markdown references (fix the doc, or allowlist with a reason "
        "in tests/doc_references_allowlist.txt):\n" + "\n".join(errors)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=None, help="Git base ref to diff against")
    args = parser.parse_args()
    base_ref = args.base or _resolve_base()
    if base_ref is None:
        sys.exit("no base ref found; pass --base")
    found_errors = run(base_ref)
    print("\n".join(found_errors) if found_errors else "doc references OK")
    sys.exit(1 if found_errors else 0)
