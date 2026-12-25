"""One build-chain runtime inventory, shared by selection and the action key.

`plan-package-factory.py` decides which cells a changed script can affect.
`tideforge-action-cache.py` decides which scripts make a cell's output
reusable. Two hand-maintained lists drifted: parse-build-order.py and
extract-buildroot-manifest.py were selected as renderer inputs but omitted
from the key, so an edit to either could restore output built by the old
script.

The inventory must describe what the chain actually executes, including the
helpers invoked from its sourced backend modules.
"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import shutil

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_chain_inputs", ROOT / "scripts" / "build_chain_inputs.py"
)
inputs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inputs)


def test_inventory_is_one_module_used_by_both_readers():
    planner = (ROOT / "scripts" / "plan-package-factory.py").read_text()
    cache = (ROOT / "scripts" / "tideforge-action-cache.py").read_text()
    assert "build_chain_inputs" in planner
    assert "build_chain_inputs" in cache
    assert "native_renderers = [" not in cache
    assert 'NATIVE_INPUTS = {"scripts/build-chain.sh"' not in planner


@pytest.mark.parametrize(
    "script",
    [
        "scripts/build_chain_inputs.py",
        "scripts/build-chain.sh",
        "scripts/run-package-factory-cell.sh",
        "scripts/parse-build-order.py",
        "scripts/extract-buildroot-manifest.py",
        "scripts/ghcr-repo-shim.sh",
        "scripts/ghcr-repo-shim.py",
        "scripts/rpm_vercmp.py",
        "scripts/resolve-named-packages.py",
        "scripts/candidate-rpm-repository.py",
        "scripts/alma-rpmbuild-guard.py",
        "scripts/alma-candidate-snapshot.py",
        "scripts/alma-candidate-resume.py",
        "scripts/github_api.py",
        "scripts/import-fedora-distgit.py",
        "scripts/report-failed-packages.py",
    ],
)
def test_every_inventory_entry_exists(script):
    assert (ROOT / script).is_file()


# Every spelling the chain uses: ${SCRIPT_DIR}/<file>, ${REPO_ROOT}/scripts/<file>
# and, from a module in lib/build-chain/, $(dirname "${BASH_SOURCE[0]}")/../../<file>.
# Any extension counts, and so does a nested path.
INVOKED = re.compile(
    r"\$(?:\{SCRIPT_DIR\}|SCRIPT_DIR\b|(?:\{REPO_ROOT\}|REPO_ROOT\b)\"?/scripts"
    r"|\(dirname \"\$\{BASH_SOURCE\[0\]\}\"\)/\.\./\.\.)"
    r"\"?/([A-Za-z0-9_][A-Za-z0-9_./-]*)"
)


def executable_lines(text: str) -> str:
    """Drop comment lines: repo.sh names diff-buildroots.py in one."""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def invoked_scripts(root: pathlib.Path) -> set[str]:
    """Every script the chain and its modules invoke, repository-relative.

    The modules are globbed, never listed: a list here would drift the same way
    the two production lists did.
    """
    files = [
        root / "scripts" / "build-chain.sh",
        *sorted((root / "scripts" / "lib" / "build-chain").glob("*.sh")),
    ]
    return {
        f"scripts/{name}"
        for path in files
        for name in INVOKED.findall(executable_lines(path.read_text()))
    }


def declared_scripts(root: pathlib.Path) -> frozenset[str]:
    return (
        inputs.COMMON_INPUTS
        | inputs.ALMA_INPUTS
        | inputs.DISTGIT_INPUTS
        | inputs.backend_modules(root)
    )


def test_inventory_covers_every_script_invoked_by_the_chain():
    called = invoked_scripts(ROOT)
    # One known call per spelling, so a scan that finds nothing cannot pass.
    assert "scripts/parse-build-order.py" in called
    assert "scripts/extract-buildroot-manifest.py" in called
    assert "scripts/rpm_vercmp.py" in called
    assert inputs.backend_modules(ROOT) <= called
    undeclared = called - declared_scripts(ROOT)
    assert not undeclared, f"executed but not in the shared inventory: {sorted(undeclared)}"


def test_inventory_covers_every_script_invoked_by_the_cell_runner():
    # Only the runner's build-chain branch: the Tideforge branch invokes a
    # different set of scripts that is hashed by action_inputs(), not here.
    runner = (ROOT / "scripts" / "run-package-factory-cell.sh").read_text()
    branch = runner.split("if [[ $engine == build-chain ]]; then", 1)[1].split("exit 0", 1)[0]
    called = set(
        re.findall(r"\bscripts/[A-Za-z0-9_][A-Za-z0-9_./-]*", executable_lines(branch))
    )
    assert "scripts/build-chain.sh" in called
    undeclared = called - declared_scripts(ROOT)
    assert not undeclared, f"executed but not in the shared inventory: {sorted(undeclared)}"


@pytest.mark.parametrize(
    "call",
    [
        'python3 "${SCRIPT_DIR}/undeclared-helper.py"',
        'bash "${SCRIPT_DIR}/undeclared-helper.sh"',
        'python3 "${REPO_ROOT}/scripts/undeclared-helper.py"',
        'bash "$REPO_ROOT/scripts/undeclared-helper.sh"',
        'python3 "$(dirname "${BASH_SOURCE[0]}")/../../undeclared-helper.py"',
    ],
)
@pytest.mark.parametrize(
    "caller",
    [
        "scripts/build-chain.sh",
        *sorted(inputs.backend_modules(ROOT)),
        "scripts/lib/build-chain/a-future-module.sh",
    ],
)
def test_an_undeclared_helper_is_detected_wherever_it_is_added(tmp_path, caller, call):
    shutil.copytree(
        ROOT / "scripts" / "lib" / "build-chain",
        tmp_path / "scripts" / "lib" / "build-chain",
    )
    shutil.copy(ROOT / "scripts" / "build-chain.sh", tmp_path / "scripts")
    with (tmp_path / caller).open("a") as script:
        script.write(f"\n{call}\n")
    undeclared = invoked_scripts(tmp_path) - declared_scripts(tmp_path)
    assert {pathlib.PurePosixPath(path).stem for path in undeclared} == {"undeclared-helper"}


def test_backend_modules_are_discovered_from_disk():
    assert inputs.backend_modules(ROOT) == frozenset(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "scripts" / "lib" / "build-chain").glob("*.sh")
    )


def test_runtime_scope_matches_what_each_target_executes():
    plain = inputs.runtime_inputs(ROOT, target="el10", manifest_text="tiers: []\n")
    assert "scripts/parse-build-order.py" in plain
    assert "scripts/extract-buildroot-manifest.py" in plain
    assert "scripts/candidate-rpm-repository.py" not in plain
    assert "scripts/import-fedora-distgit.py" not in plain

    distgit = inputs.runtime_inputs(ROOT, target="el10", manifest_text="distgit: demo\n")
    assert "scripts/import-fedora-distgit.py" in distgit

    alma = inputs.runtime_inputs(ROOT, target="alma10", manifest_text="tiers: []\n")
    assert inputs.ALMA_INPUTS <= alma


def test_touches_build_chain_keeps_renderer_selection_behavior():
    assert inputs.touches_build_chain({"scripts/build-chain.sh"})
    assert inputs.touches_build_chain({"scripts/parse-build-order.py"})
    assert inputs.touches_build_chain({"scripts/extract-buildroot-manifest.py"})
    assert inputs.touches_build_chain({"scripts/lib/build-chain/repo.sh"})
    assert not inputs.touches_build_chain({"scripts/import-fedora-distgit.py"})
    assert inputs.touches_distgit({"scripts/import-fedora-distgit.py"})
