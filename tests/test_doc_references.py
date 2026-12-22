"""Relative-link and doc-path resolver for changed Markdown.

Ruling on tuna-os/tromso#467, item (3) (tracked in tuna-os/tunaos-packages#799).
Only the ``*.md`` files that the change modifies against its merge base with
the PR base are checked, so existing debt in untouched files does not fail
unrelated PRs.

Check 1: each relative Markdown link ``[text](path)`` or
         ``[text](path#anchor)`` resolves from the directory of the file
         that holds it. Images and reference-style links count as links.
Check 2: each backticked token that starts with a top-level entry of this
         repository (for example ``scripts/foo.sh``) resolves from the
         repository root. A pytest node id (``tests/test_x.py::test_y``)
         resolves when the file defines ``test_y``.

References resolve against the files git knows about, never against the host
filesystem, so the result does not depend on the machine or on what other
tests write. Exceptions go in ``tests/doc_references_allowlist.txt``, each with
a one-line reason.

Nothing here uses the network. CI fetches the base before it runs pytest and
names it in ``DOC_REFS_BASE`` (``.tekton/lint.yaml`` for pull requests,
``.github/workflows/lint.yml`` for the merge queue).

Run standalone (for a Markdown-only change)::

    python3 tests/test_doc_references.py [--base upstream/main]
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml
from markdown_it import MarkdownIt
from markdown_it.rules_inline import backtick, image, link

REPO = Path(__file__).resolve().parent.parent
ALLOWLIST = Path(__file__).resolve().parent / "doc_references_allowlist.txt"

URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
LINENO_RE = re.compile(r":\d+(?:-\d+)?$")
PLACEHOLDER_CHARS = set("<>{}$*?|\\ ~=,;()[]\"'")
REFERENCE_TOKENS = {"code_inline": "content", "link_open": "href", "image": "src"}


def load_allowlist(path: Path = ALLOWLIST) -> list[tuple[str, str]]:
    """Return (markdown-file-or-*, reference) pairs. Each entry needs a reason."""
    entries: list[tuple[str, str]] = []
    if not path.is_file():
        return entries
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Split on " :: " with spaces: a pytest node id holds a bare "::".
        parts = [p.strip() for p in line.split(" :: ", 2)]
        if len(parts) != 3 or not all(parts):
            raise ValueError(
                f"{path}:{lineno}: expected '<file|*> :: <reference> :: <reason>'"
            )
        entries.append((parts[0], parts[1]))
    return entries


def _allowed(allow: list[tuple[str, str]], rel_md: str, ref: str) -> bool:
    norm = ref.rstrip("/")
    return any(f in ("*", rel_md) and r.rstrip("/") == norm for f, r in allow)


def _recording(rule):
    """Wrap an inline rule so the token it adds remembers its source offset."""

    def wrapped(state, silent: bool) -> bool:
        start, count = state.pos, len(state.tokens)
        if not rule(state, silent):
            return False
        for token in state.tokens[count:]:
            if token.type in REFERENCE_TOKENS:
                token.meta["pos"] = start
                break
        return True

    return wrapped


def _drop_footnotes(state) -> None:
    """``[^1]: word`` is a GitHub footnote, not a link definition for ``word``."""
    references = state.env.get("references", {})
    for label in [label for label in references if label.startswith("^")]:
        del references[label]


def _markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark").enable("table")
    # Keep targets as written, so messages and allowlist entries match the doc.
    md.normalizeLink = lambda url: url
    md.validateLink = lambda url: True
    md.inline.ruler.at("backticks", _recording(backtick))
    md.inline.ruler.at("link", _recording(link))
    md.inline.ruler.at("image", _recording(image))
    md.core.ruler.before("inline", "drop_footnotes", _drop_footnotes)
    return md


MARKDOWN = _markdown()


def _references(text: str) -> Iterator[tuple[int, str, str]]:
    """Yield (line number, token type, target) for code spans, links and images."""
    first_line = 0
    for block in MARKDOWN.parse(text):
        if block.map:
            first_line = block.map[0]
        for token in block.children or ():
            attr = REFERENCE_TOKENS.get(token.type)
            if attr is None:
                continue
            target = token.content if attr == "content" else str(token.attrs[attr])
            offset = block.content.count("\n", 0, token.meta.get("pos", 0))
            yield first_line + offset + 1, token.type, target


def _git(*args: str, root: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def _is_commit(ref: str, root: Path) -> bool:
    try:
        _git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}", root=root)
    except RuntimeError:
        return False
    return True


def _names(output: str) -> list[str]:
    return [name for name in output.split("\0") if name]


class Tree:
    """The files and directories of a checkout, as git sees them."""

    def __init__(self, root: Path) -> None:
        tracked = _names(_git("ls-files", "-z", root=root))
        # A new file that is not added yet counts as present, but only tracked
        # files decide what is a top-level entry: other tests create scratch
        # directories in the checkout while this one runs.
        new = _names(_git("ls-files", "-z", "--others", "--exclude-standard", root=root))
        self.root = root
        self.tops = {name.split("/", 1)[0] for name in tracked}
        self.paths = {"."}
        for name in (*tracked, *new):
            path = Path(name)
            if (root / path).is_file():
                self.paths.add(path.as_posix())
                self.paths.update(parent.as_posix() for parent in path.parents)

    def has(self, path: str) -> bool:
        """Whether a root-relative path exists; one that leaves the root does not."""
        return posixpath.normpath(path) in self.paths


def _check_code(target: str, rel_md: str, tree: Tree, allow: list[tuple[str, str]]) -> str | None:
    tok = LINENO_RE.sub("", target.strip().rstrip(".,:;")).split("#", 1)[0]
    if "/" not in tok or set(tok) & PLACEHOLDER_CHARS:
        return None
    if tok.split("/", 1)[0] not in tree.tops or _allowed(allow, rel_md, tok):
        return None
    path, _, node = tok.partition("::")
    if not tree.has(path):
        return f"missing path `{tok}`"
    if node and path.endswith(".py"):
        source = (tree.root / path).read_text(encoding="utf-8", errors="replace")
        for name in node.split("::"):
            pattern = rf"^\s*(?:async\s+)?(?:def|class)\s+{re.escape(name)}\b"
            if not re.search(pattern, source, re.MULTILINE):
                return f"missing test `{tok}`"
    return None


def _check_link(target: str, rel_md: str, tree: Tree, allow: list[tuple[str, str]]) -> str | None:
    if target.startswith("//") or URL_RE.match(target):
        return None
    path = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
    if not path:
        return None
    # GitHub resolves a leading "/" from the repository root.
    full = path.lstrip("/") if path.startswith("/") else f"{posixpath.dirname(rel_md)}/{path}"
    if tree.has(full.lstrip("/") or "."):
        return None
    if _allowed(allow, rel_md, target) or _allowed(allow, rel_md, path):
        return None
    return f"broken link ({target})"


def check_file(rel_md: str, tree: Tree, allow: list[tuple[str, str]]) -> list[str]:
    """Return 'file:line: message' strings for unresolved references."""
    text = (tree.root / rel_md).read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    for lineno, kind, target in _references(text):
        check = _check_code if kind == "code_inline" else _check_link
        message = check(target, rel_md, tree, allow)
        if message:
            errors.append(f"{rel_md}:{lineno}: {message}")
    return errors


def changed_markdown(base: str, root: Path) -> list[str]:
    """Return the *.md files that differ from the merge base with ``base``.

    The comparison is with the working tree, so uncommitted edits count too.
    """
    return _names(
        _git(
            "diff", "--name-only", "-z", "--diff-filter=d", "--merge-base", base, "--", "*.md",
            root=root,
        )
    )


def run(base: str, root: Path = REPO, allowlist_path: Path = ALLOWLIST) -> list[str]:
    """Check all changed *.md files against base and return error messages."""
    allow = load_allowlist(allowlist_path)
    tree = Tree(root)
    return [
        error for rel_md in changed_markdown(base, root) for error in check_file(rel_md, tree, allow)
    ]


def resolve_base(root: Path = REPO) -> str | None:
    """Return the ref to compare with, or None on a workstation that has none.

    There is deliberately no ``HEAD^1`` fallback: on a branch that merged main
    it is the old branch tip, and on any other branch it hides all commits but
    the last. An explicit base that does not resolve, or no base in CI, raises:
    either would otherwise check the wrong files or none.
    """
    explicit = os.environ.get("DOC_REFS_BASE")
    if explicit is not None:
        if not _is_commit(explicit, root):
            raise RuntimeError(f"DOC_REFS_BASE={explicit!r} is not a commit in this checkout")
        return explicit
    for candidate in ("upstream/main", "origin/main", "main"):
        if _is_commit(candidate, root):
            return candidate
    if os.environ.get("CI"):
        raise RuntimeError("no base ref in CI: fetch the PR base and set DOC_REFS_BASE")
    return None


# --- self-test -------------------------------------------------------------


def _write(root: Path, files: dict[str, str]) -> None:
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def _test_git(root: Path, *args: str) -> str:
    return _git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                "-c", "commit.gpgsign=false", *args, root=root)


def _commit(root: Path, files: dict[str, str]) -> str:
    """Write files, commit them and return the new commit."""
    _write(root, files)
    _test_git(root, "add", ".")
    _test_git(root, "commit", "-q", "-m", "change")
    return _test_git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository on branch ``main`` whose ``debt.md`` is already broken."""
    root = tmp_path / "repo"
    root.mkdir()
    _test_git(root, "init", "-q", "-b", "main")
    _commit(
        root,
        {
            "debt.md": "Stale [old](gone.md) and `scripts/old.sh`.\n",
            "docs/other.md": "# Other\n",
            "docs/x(1).md": "# Parentheses\n",
            "docs/with space.md": "# Space\n",
            "scripts/real.sh": "#!/usr/bin/bash\n",
            "scripts/other.py": (
                "def test_here():\n    pass\n\n\n"
                "class TestSuite:\n    def test_method(self):\n        pass\n"
            ),
        },
    )
    return root


@pytest.fixture
def no_ci(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The environment of a workstation, whatever this suite runs in."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("DOC_REFS_BASE", raising=False)
    return monkeypatch


def _check(root: Path, body: str, allow: list[tuple[str, str]] | None = None) -> list[str]:
    _write(root, {"docs/page.md": body})
    return check_file("docs/page.md", Tree(root), allow or [])


def test_resolver_fails_on_broken_link_and_missing_path(repo: Path):
    """Fixture that must fail: broken relative link, missing path, missing test."""
    assert _check(
        repo,
        "# Broken\n"
        "See [gone](missing.md#sec).\n"
        "Run `scripts/nope.sh`.\n"
        "Node `scripts/other.py::test_here` and `scripts/other.py::test_gone`.\n"
        "Node `scripts/other.py::TestSuite::test_gone`.\n",
    ) == [
        "docs/page.md:2: broken link (missing.md#sec)",
        "docs/page.md:3: missing path `scripts/nope.sh`",
        "docs/page.md:4: missing test `scripts/other.py::test_gone`",
        "docs/page.md:5: missing test `scripts/other.py::TestSuite::test_gone`",
    ]


def test_resolver_passes_on_good_references(repo: Path):
    """Fixture that must pass: valid links, paths, URLs, anchors, and fenced blocks."""
    assert _check(
        repo,
        "# Good\n"
        "[ok](other.md#top) [web](https://example.org/x) "
        "[mail](mailto:dev@example.org) [anchor](#here) <https://example.org>\n"
        "[dir](../scripts/) [root](/scripts/real.sh) [top](..)\n"
        "Run `scripts/real.sh`, `scripts/real.sh:12-15`, or `scripts/*.sh`.\n"
        "Tests `scripts/other.py::test_here` and `scripts/other.py::TestSuite::test_method`.\n"
        "`not_a_top_dir/file.sh` is ignored.\n"
        "```markdown\n"
        "[ignored](nothing.md) `scripts/ignored.sh`\n"
        "```\n",
    ) == []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("[a](x(1).md)\n", id="parentheses"),
        pytest.param("[a](<x(1).md>) [b](<with space.md>) [c](with%20space.md)\n", id="escapes"),
        pytest.param("[a](other.md 'title') [b](other.md (title))\n", id="titles"),
        pytest.param("Text.\n\n    [code](missing.md) `scripts/nope.sh`\n", id="indented-code"),
        pytest.param("- item\n\n      [code](missing.md)\n", id="indented-code-in-list"),
        pytest.param("``[code](missing.md)``\n", id="double-backtick-span"),
        pytest.param("<!--\n[old](missing.md) `scripts/nope.sh`\n-->\n", id="html-comment"),
        pytest.param("\\[text](missing.md)\n", id="escaped-bracket"),
        pytest.param("Claim[^1].\n\n[^1]: ibid\n", id="footnote"),
    ],
)
def test_markdown_that_holds_no_broken_reference(repo: Path, body: str):
    assert _check(repo, body) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param("[a](y(1).md)\n", ["1: broken link (y(1).md)"], id="parentheses"),
        pytest.param("[a](missing.md 'title')\n", ["1: broken link (missing.md)"], id="title"),
        pytest.param(
            "[![img](missing.png)](missing2.md)\n",
            ["1: broken link (missing2.md)", "1: broken link (missing.png)"],
            id="badge",
        ),
        pytest.param(
            "First line.\nA [wrapped\nlink](missing.md) and\n[next](missing2.md).\n",
            ["2: broken link (missing.md)", "4: broken link (missing2.md)"],
            id="wrapped-link",
        ),
        pytest.param(
            "- item\n\n    [nested](missing.md)\n",
            ["3: broken link (missing.md)"],
            id="indented-list-content",
        ),
        pytest.param(
            "> quote\n> [a](missing.md)\n", ["2: broken link (missing.md)"], id="blockquote"
        ),
        pytest.param(
            "| a | b |\n|---|---|\n| x | `scripts/nope.sh` |\n",
            ["3: missing path `scripts/nope.sh`"],
            id="table",
        ),
        pytest.param(
            "See [a][ref].\n\n[ref]: missing.md\n",
            ["1: broken link (missing.md)"],
            id="reference-style",
        ),
        pytest.param(
            "[`scripts/nope.sh`](missing.md)\n",
            ["1: broken link (missing.md)", "1: missing path `scripts/nope.sh`"],
            id="code-in-link",
        ),
    ],
)
def test_every_form_of_broken_reference_is_reported(repo: Path, body: str, expected: list[str]):
    assert _check(repo, body) == [f"docs/page.md:{line}" for line in expected]


def test_references_outside_the_repository_are_broken(repo: Path):
    """A path that exists on this host but not in the repository does not count."""
    _write(repo.parent, {"sibling/real.md": "# Sibling\n"})
    _write(repo, {".gitignore": "/scripts/cache/\n", "scripts/cache/local.md": "ignored\n"})
    assert _check(
        repo,
        "[a](../../sibling/real.md) [b](/../sibling/real.md)\n"
        "`scripts/../../sibling/real.md`\n"
        "`scripts/cache/local.md`\n",
    ) == [
        "docs/page.md:1: broken link (../../sibling/real.md)",
        "docs/page.md:1: broken link (/../sibling/real.md)",
        "docs/page.md:2: missing path `scripts/../../sibling/real.md`",
        "docs/page.md:3: missing path `scripts/cache/local.md`",
    ]


def test_allowlist_suppresses_with_reason(repo: Path):
    """Allowlisted file-specific and wildcard references do not fail."""
    allowlist = repo.parent / "allow.txt"
    allowlist.write_text(
        "# comment\n"
        "docs/page.md :: build.md :: generated by the build\n"
        "* :: scripts/generated :: exists at run time\n"
        "* :: scripts/gen.py::test_x :: generated test\n",
        encoding="utf-8",
    )
    body = "[generated](build.md), `scripts/generated/` and `scripts/gen.py::test_x`.\n"
    assert len(_check(repo, body)) == 3
    assert _check(repo, body, load_allowlist(allowlist)) == []


def test_allowlist_entries_have_reasons(tmp_path: Path):
    """Every repo allowlist entry must carry a non-empty reason."""
    entries = load_allowlist()
    assert entries, "tests/doc_references_allowlist.txt should document allowlisted exceptions"
    bad = tmp_path / "allow.txt"
    bad.write_text("docs/a.md :: scripts/missing.sh\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_allowlist(bad)


def test_only_changed_markdown_is_checked(repo: Path, no_ci: pytest.MonkeyPatch):
    """Broken references in untouched docs are ignored; every commit of a branch counts."""
    _test_git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, {"good.md": "Points to `scripts/real.sh`.\n"})
    base = resolve_base(repo)
    assert base == "main"
    assert run(base, repo) == []

    _commit(repo, {"b\u00e4d.md": "Broken [link](missing.md).\n"})
    _commit(repo, {"last.md": "Fine.\n"})
    assert run(base, repo) == ["b\u00e4d.md:1: broken link (missing.md)"]


def test_a_branch_that_merged_main_is_not_charged_for_main(repo: Path, no_ci: pytest.MonkeyPatch):
    """HEAD^1 of a "Merge branch 'main'" commit is the old branch tip, not the base."""
    _test_git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, {"mine.md": "Broken [link](missing.md).\n"})
    _test_git(repo, "checkout", "-q", "main")
    _commit(repo, {"more-debt.md": "Broken [link](missing.md).\n"})
    _test_git(repo, "checkout", "-q", "feature")
    _test_git(repo, "merge", "-q", "--no-edit", "main")
    base = resolve_base(repo)
    assert base is not None
    assert run(base, repo) == ["mine.md:1: broken link (missing.md)"]


def _depth_1_checkout(origin: Path, revision: str) -> Path:
    """A checkout with one commit, no remote and no branch."""
    checkout = origin.parent / "checkout"
    checkout.mkdir()
    _test_git(checkout, "init", "-q", "-b", "scratch")
    _test_git(checkout, "fetch", "-q", "--depth", "1", origin.as_uri(), revision)
    _test_git(checkout, "checkout", "-q", "--detach", "FETCH_HEAD")
    return checkout


def test_a_checkout_without_a_base_never_passes_in_ci(repo: Path, no_ci: pytest.MonkeyPatch):
    checkout = _depth_1_checkout(repo, _commit(repo, {"a.md": "[x](nope.md)\n"}))
    assert resolve_base(checkout) is None
    no_ci.setenv("CI", "true")
    with pytest.raises(RuntimeError, match="no base ref in CI"):
        resolve_base(checkout)


def test_a_base_without_shared_history_is_an_error(repo: Path):
    old = _test_git(repo, "rev-parse", "HEAD").strip()
    checkout = _depth_1_checkout(repo, _commit(repo, {"a.md": "[x](nope.md)\n"}))
    _test_git(checkout, "fetch", "-q", "--depth", "1", repo.as_uri(), old)
    with pytest.raises(RuntimeError, match="merge base"):
        run(old, checkout)


@pytest.mark.parametrize("base", ["no-such-ref", ""])
def test_an_explicit_base_must_resolve(repo: Path, no_ci: pytest.MonkeyPatch, base: str):
    """No fallback to main, which exists here."""
    no_ci.setenv("DOC_REFS_BASE", base)
    with pytest.raises(RuntimeError, match="DOC_REFS_BASE"):
        resolve_base(repo)


def test_the_pull_request_pipeline_gives_the_resolver_its_base(
    repo: Path, no_ci: pytest.MonkeyPatch
):
    """Run the fetch of .tekton/lint.yaml's clone step, then the resolver as its checks step does."""
    text = (REPO / ".tekton/lint.yaml").read_text(encoding="utf-8")
    spec = yaml.safe_load(text)["spec"]
    params = {param["name"]: param["value"] for param in spec["params"]}
    assert params["base_branch"] == "{{ target_branch }}"
    (task,) = spec["pipelineSpec"]["tasks"]
    assert {"name": "base_branch", "value": "$(params.base_branch)"} in task["params"]
    steps = {step["name"]: step for step in task["taskSpec"]["steps"]}
    assert {"name": "BASE_BRANCH", "value": "$(params.base_branch)"} in steps["clone"]["env"]
    checks_env = {item["name"]: item["value"] for item in steps["checks"]["env"]}

    _test_git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, {"README.md": "[x](nope.md) and `scripts/nope.sh`.\n"})
    revision = _commit(repo, {"last.md": "Fine.\n"})
    _test_git(repo, "checkout", "-q", "main")
    _commit(repo, {"more-debt.md": "Broken [link](missing.md).\n"})

    # The rest of the step fetches the consumer checkout from GitHub.
    fetch, marker, _ = steps["clone"]["script"].partition("# lint.yml's")
    assert marker
    workspace = repo.parent / "workspace"
    workspace.mkdir()
    env = {**os.environ, "REPO": repo.as_uri(), "REV": revision, "BASE_BRANCH": "main"}
    subprocess.run(["bash", "-c", fetch], cwd=workspace, env=env, check=True)

    no_ci.setenv("DOC_REFS_BASE", checks_env["DOC_REFS_BASE"])
    checkout = workspace / "repo"
    assert _test_git(checkout, "rev-parse", "HEAD").strip() == revision
    base = resolve_base(checkout)
    assert base is not None
    assert run(base, checkout) == [
        "README.md:1: broken link (nope.md)",
        "README.md:1: missing path `scripts/nope.sh`",
    ]


def test_the_merge_queue_gives_the_resolver_its_base():
    workflow = yaml.safe_load((REPO / ".github/workflows/lint.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["pytest"]["steps"]
    checkout = next(step for step in steps if "actions/checkout@" in step.get("uses", ""))
    assert checkout["with"]["fetch-depth"] == 0
    pytest_step = next(step for step in steps if step.get("name") == "Run pytest")
    assert pytest_step["env"]["DOC_REFS_BASE"] == (
        "${{ github.event.merge_group.base_sha || 'origin/main' }}"
    )


def test_changed_markdown_resolves_references():
    """Changed Markdown files against the PR base have no unresolved references."""
    base = resolve_base()
    if base is None:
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
    base_ref = args.base or resolve_base()
    if base_ref is None:
        sys.exit("no base ref found; pass --base")
    found_errors = run(base_ref)
    print("\n".join(found_errors) if found_errors else "doc references OK")
    sys.exit(1 if found_errors else 0)
