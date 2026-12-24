"""A spec must not declare a Source or Patch inside a rhel/fedora conditional.

build-chain.sh builds every SRPM in the Fedora mock-runner image, and the
target chroot rebuilds it. A declaration under `%if 0%{?rhel}` is invisible to
the first step and required by the second, so the rebuild stops on "Bad file:
... No such file or directory" (gnome51 mutter on EL10, #1522). Declare the
file unconditionally and put the condition around its use in %prep.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTTER = ROOT / "src" / "gnome-51" / "mutter" / "mutter.spec"

DISTRO = re.compile(r"\b(rhel|fedora)\b")
IF = re.compile(r"^\s*%if")
ELSE = re.compile(r"^\s*%(else|elif)")
ENDIF = re.compile(r"^\s*%endif\b")
DECLARATION = re.compile(r"^\s*(source|patch)\d*\s*:", re.IGNORECASE)
# The one-line form: %{?rhel:Patch100: el10.patch}
INLINE = re.compile(r"^\s*%\{!?\?!?(rhel|fedora):\s*(source|patch)\d*\s*:", re.IGNORECASE)


def offenders(text: str) -> list[tuple[int, str]]:
    found = []
    # One entry per open %if: whether any of its branches tests the distro.
    # An %else of a distro test depends on the distro as well.
    stack: list[bool] = []
    for number, line in enumerate(text.splitlines(), 1):
        if IF.match(line):
            stack.append(bool(DISTRO.search(line)))
        elif ELSE.match(line) and stack:
            stack[-1] = stack[-1] or bool(DISTRO.search(line))
        elif ENDIF.match(line) and stack:
            stack.pop()
        elif INLINE.match(line) or (DECLARATION.match(line) and any(stack)):
            found.append((number, line.strip()))
    return found


def test_no_spec_declares_a_source_or_patch_per_distribution():
    specs = sorted((ROOT / "src").rglob("*.spec"))
    assert len(specs) > 50
    found = {
        str(spec.relative_to(ROOT)): bad
        for spec in specs
        if (bad := offenders(spec.read_text(encoding="utf-8", errors="replace")))
    }
    assert not found, found


def test_mutter_applies_the_el10_patch_only_on_rhel():
    text = MUTTER.read_text(encoding="utf-8")
    prep = text.split("\n%prep\n", 1)[1].split("\n%build\n", 1)[0]
    # -N: autosetup must not apply every declared patch.
    assert re.search(r"^%autosetup .*-N\b", prep, re.MULTILINE)
    assert "\n%autopatch -p1 -M 99\n" in prep
    assert re.search(r"^%if 0%\{\?rhel\}\n%patch -P 100 -p1\n(?:%patch .*\n)*%endif", prep, re.MULTILINE)


def test_the_rule_flags_each_conditional_form():
    assert offenders("%if 0%{?rhel}\nPatch100: a.patch\n%endif\n") == [(2, "Patch100: a.patch")]
    assert offenders("%if 0%{?fedora}\n%else\nSource1: a\n%endif\n") == [(3, "Source1: a")]
    assert offenders("%if 0%{?rhel}\n%ifarch x86_64\nPatch: a\n%endif\n%endif\n") == [(3, "Patch: a")]
    assert offenders("%{?rhel:Patch1: a.patch}\n") == [(1, "%{?rhel:Patch1: a.patch}")]


def test_the_rule_leaves_other_declarations_alone():
    assert offenders("%if 0%{?rhel}\nBuildRequires: a\n%endif\nPatch1: a.patch\n") == []
    assert offenders("%if 0%{?snapdate}\nSource0: a\n%else\nSource0: b\n%endif\n") == []
