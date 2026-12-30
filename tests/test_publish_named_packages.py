"""A publish leg can build a short, named list of packages (#1252).

The first aarch64 GNOME slice is 14 packages spread over bootstrap-07 to
layer-10. `tiers` would queue whole layers for them, so the publisher takes
`packages`: names resolved against the cell's build order, built tier by tier,
and published without anything the dispatch did not name.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
DOC = ROOT / "docs" / "HUMMINGBIRD-TARGET.md"
HELPER = ROOT / "scripts" / "resolve-named-packages.py"
RUNNER = ROOT / "scripts" / "run-package-factory-cell.sh"
PUBLISHER = ROOT / ".github" / "workflows" / "publish-build-chain-rpms.yml"

FIXTURE = """\
tiers:
  - name: one
    packages:
      - path: src/hummingbird/satyr
        distgit: satyr
      - path: src/hummingbird/unnamed
        distgit: unnamed
      - path: src/deps/fprintd
  - name: two
    packages:
      - path: src/gnome-51/nautilus
      - path: src/deps/gtkgreet
        exclude_targets: [alma10]
  - name: three
    packages:
      - path: src/deps/fprintd
"""


def resolve(order: Path, names: str, paths_file: Path, *extra: str):
    return subprocess.run(
        [sys.executable, str(HELPER), "--build-order", str(order),
         "--packages", names, "--paths-file", str(paths_file), *extra],
        capture_output=True, text=True,
    )


@pytest.fixture
def order(tmp_path) -> Path:
    path = tmp_path / "order.yml"
    path.write_text(FIXTURE)
    return path


# --- the resolver ------------------------------------------------------------

def test_resolves_distgit_and_local_entries(order, tmp_path):
    out = tmp_path / "paths"
    # Asked for out of order and twice; a two-pass entry is still one path.
    done = resolve(order, "nautilus,satyr,fprintd,satyr", out)
    assert done.returncode == 0, done.stderr
    assert sorted(out.read_text().splitlines()) == [
        "src/deps/fprintd", "src/gnome-51/nautilus", "src/hummingbird/satyr"]
    assert done.stdout.splitlines() == ["satyr"], "stdout is the dist-git imports"


def test_lists_every_unknown_name_and_writes_nothing(order, tmp_path):
    out = tmp_path / "paths"
    done = resolve(order, "satyr,nope,fprintd,missing", out)
    assert done.returncode != 0
    assert "nope" in done.stderr and "missing" in done.stderr
    assert "fprintd" not in done.stderr
    assert not out.exists() and not done.stdout


@pytest.mark.parametrize("names", ["", " ", "satyr,", "satyr, fprintd", "../satyr", "a;b", "$(id)",
                                   "satyr\n"])
def test_rejects_malformed_names(order, tmp_path, names):
    out = tmp_path / "paths"
    done = resolve(order, names, out)
    assert done.returncode != 0
    assert "malformed" in done.stderr
    assert not out.exists()


def test_a_package_excluded_for_the_target_is_not_silently_dropped(order, tmp_path):
    out = tmp_path / "paths"
    assert resolve(order, "gtkgreet", out, "--target", "el10").returncode == 0
    done = resolve(order, "gtkgreet", out, "--target", "alma10")
    assert done.returncode != 0 and "gtkgreet" in done.stderr


def test_refuses_a_distgit_entry_the_importer_would_put_elsewhere(tmp_path):
    order = tmp_path / "order.yml"
    order.write_text("tiers:\n  - name: one\n    packages:\n"
                     "      - path: src/deps/satyr\n        distgit: satyr\n")
    done = resolve(order, "satyr", tmp_path / "paths")
    assert done.returncode != 0
    assert "src/hummingbird/satyr" in done.stderr


def documented_slice() -> str:
    found = re.search(r"^packages=(\S+)$", DOC.read_text(encoding="utf-8"), re.M)
    assert found, "the first GNOME slice is not documented"
    return found.group(1)


def test_the_documented_gnome_slice_resolves_against_the_real_order(tmp_path):
    names = documented_slice().split(",")
    assert len(names) == 14 and "openpgm" in names
    out = tmp_path / "paths"
    done = resolve(ORDER, ",".join(names), out, "--target", "hummingbird")
    assert done.returncode == 0, done.stderr
    assert len(out.read_text().splitlines()) == len(names)


def test_the_documented_1308_wave_resolves_to_only_its_four_packages(tmp_path):
    section = DOC.read_text(encoding="utf-8").split(
        "## Dependencies missing beneath the target's own packages (#1308)", 1)[1].split("\n## ", 1)[0]
    commands = re.findall(r"^packages=(\S+)$", section, re.M)
    assert commands == ["mesa-demos,newt,openpgm,tslib"]
    out = tmp_path / "paths"
    done = resolve(ORDER, commands[0], out, "--target", "hummingbird")
    assert done.returncode == 0, done.stderr
    assert sorted(out.read_text().splitlines()) == [
        f"src/hummingbird/{n}" for n in ("mesa-demos", "newt", "openpgm", "tslib")]


# --- the declared tier -------------------------------------------------------

def test_bootstrap_07_to_09_are_declared_and_mirrored_after_bootstrap_06():
    # Local specs: stoken carries the nettle 4.0 port, ppp is held at 2.5.1, and
    # gnome-user-share names its systemd user unit directory; bootstrap-10..12
    # build qt6-qttools and its Qt6 prerequisites before layer-00, and
    # bootstrap-13 the headers that layer-00 compiles against (#821).
    expected = [
        {"name": "bootstrap-07", "packages": [
            {"path": "src/hummingbird/openpgm", "distgit": "openpgm"},
            {"path": "src/hummingbird/stoken"},
            {"path": "src/hummingbird/ppp"}]},
        {"name": "bootstrap-08", "packages": [
            {"path": f"src/hummingbird/{n}", "distgit": n} for n in ("mesa-demos", "newt", "tslib")]},
        {"name": "bootstrap-09", "packages": [
            {"path": "src/hummingbird/gnome-user-share"}]},
        {"name": "bootstrap-10", "packages": [
            {"path": f"src/hummingbird/{n}", "distgit": n}
            for n in ("qt6-qtlanguageserver", "qt6-qtshadertools")]},
        {"name": "bootstrap-11", "packages": [
            {"path": "src/hummingbird/qt6-qtdeclarative", "distgit": "qt6-qtdeclarative"}]},
        {"name": "bootstrap-12", "packages": [
            {"path": "src/hummingbird/qt6-qttools", "distgit": "qt6-qttools"}]},
        {"name": "bootstrap-13", "packages": [
            {"path": f"src/hummingbird/{n}", "distgit": n}
            for n in ("spirv-headers", "vulkan-headers")]},
    ]
    order = yaml.safe_load(ORDER.read_text())["tiers"]
    for tiers in (yaml.safe_load(CATALOG.read_text())["bootstrap"], order):
        at = [t["name"] for t in tiers].index("bootstrap-07")
        assert tiers[at - 1]["name"] == "bootstrap-06"
        assert tiers[at : at + 7] == expected
    assert order[at + 7]["name"] == "layer-00"


# --- the cell script ---------------------------------------------------------

@pytest.fixture
def cell(tmp_path, order):
    """The real runner and resolver beside a stub importer and stub chain."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(RUNNER, scripts)
    if HELPER.exists():
        shutil.copy(HELPER, scripts)
    (scripts / "import-fedora-distgit.py").write_text(
        "import sys\nopen('import.log', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n")
    chain = scripts / "build-chain.sh"
    chain.write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' \"$*\" > chain.log\n"
        "while (($#)); do [[ $1 == --packages-file ]] && cp \"$2\" built.txt; shift; done\n")
    chain.chmod(0o755)

    def run(**env):
        base = {k: v for k, v in os.environ.items()
                if k not in ("TIERS", "PACKAGES", "CHAIN_PACKAGES_FILE", "CHAIN_SERVED_NVRS",
                             "GITHUB_OUTPUT")}
        base.update(
            CELL_ID="c", ENGINE="build-chain", TARGET="hummingbird", ARCHITECTURE="aarch64",
            IMAGE="i", MANIFEST=str(order), MOCK_CONFIG="m", SOURCE_DATE_EPOCH="1",
            # The interpreter with PyYAML, ahead of the system's.
            PATH=f"{Path(sys.executable).parent}:{os.environ['PATH']}")
        base.update(env)
        return subprocess.run(["bash", "scripts/run-package-factory-cell.sh"], cwd=tmp_path,
                              env=base, capture_output=True, text=True)

    def read(name):
        path = tmp_path / name
        return path.read_text() if path.exists() else None

    run.read = read
    return run


def test_packages_mode_builds_the_named_paths_tier_by_tier(cell):
    done = cell(PACKAGES="nautilus,satyr")
    assert done.returncode == 0, done.stderr
    args = cell.read("chain.log").split()
    assert "--packages-file" in args
    # --stream has no tier barriers: nautilus must wait for libadwaita.
    assert "--stream" not in args and "--tiers" not in args
    assert sorted(cell.read("built.txt").splitlines()) == [
        "src/gnome-51/nautilus", "src/hummingbird/satyr"]


def test_packages_mode_imports_only_the_named_distgit_packages(cell):
    assert cell(PACKAGES="nautilus,satyr").returncode == 0
    args = cell.read("import.log").split()
    assert args[args.index("--package") + 1] == "satyr" and args.count("--package") == 1
    assert "--build-order" not in args
    assert args[args.index("--branch") + 1] == "rawhide"
    # The build order's `distgit_branch:` pins apply to named imports (#1541).
    assert args[args.index("--branches-from") + 1].endswith(".yml")
    assert "--state" in args and "--release-bump" in args


def test_packages_mode_imports_nothing_for_local_specs(cell):
    assert cell(PACKAGES="nautilus").returncode == 0
    assert cell.read("import.log") is None


@pytest.mark.parametrize("env", [
    {"PACKAGES": "satyr", "TIERS": "one"},
    {"PACKAGES": "satyr", "CHAIN_PACKAGES_FILE": "/dev/null"},
    {"PACKAGES": "satyr,nope"},
    {"PACKAGES": "satyr;id"},
])
def test_a_refused_list_imports_and_builds_nothing(cell, env):
    done = cell(**env)
    assert done.returncode != 0
    assert "PACKAGES" in done.stderr or "nope" in done.stderr or "malformed" in done.stderr
    assert cell.read("import.log") is None and cell.read("chain.log") is None


def test_without_packages_the_other_modes_are_unchanged(cell, tmp_path):
    assert cell(PACKAGES="", TIERS="one,two").returncode == 0
    assert "--stream --tiers one,two" in cell.read("chain.log")
    assert "--packages-file" not in cell.read("chain.log")
    assert "--tier one --tier two" in cell.read("import.log")

    shard = tmp_path / "shard"
    shard.write_text("src/deps/fprintd\n")
    assert cell(CHAIN_PACKAGES_FILE=str(shard), TIERS="one").returncode == 0
    assert f"--stream --tiers one --packages-file {shard}" in cell.read("chain.log")


def test_a_named_wave_ignores_the_served_nvr_list(cell):
    # A named wave is an explicit rebuild (the Qt 6.12 move): skipping the NVRs
    # already served left 4 of 51 packages unbuilt in run 52397837625.
    done = cell(PACKAGES="nautilus,satyr", CHAIN_SERVED_NVRS="/tmp/served.txt")
    assert done.returncode == 0, done.stderr
    assert "--served-nvrs" not in cell.read("chain.log")


def test_a_fanout_shard_still_passes_the_served_nvr_list(cell, tmp_path):
    shard = tmp_path / "shard"
    shard.write_text("src/deps/fprintd\n")
    done = cell(CHAIN_PACKAGES_FILE=str(shard), TIERS="one", CHAIN_SERVED_NVRS="/tmp/served.txt")
    assert done.returncode == 0, done.stderr
    assert "--served-nvrs /tmp/served.txt" in cell.read("chain.log")


# --- the workflow ------------------------------------------------------------

@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(PUBLISHER.read_text(encoding="utf-8"))


def step(workflow, job, **want):
    for candidate in workflow["jobs"][job]["steps"]:
        if all(candidate.get(k) == v for k, v in want.items()):
            return candidate
    raise AssertionError(f"{job} has no step {want}")


def test_packages_is_an_optional_input_passed_only_through_env(workflow):
    # YAML 1.1 reads the `on` key as True.
    declared = workflow[True]["workflow_dispatch"]["inputs"]["packages"]
    assert (declared["required"], declared["default"], declared["type"]) == (False, "", "string")
    for job in workflow["jobs"].values():
        for candidate in job.get("steps", []):
            assert "inputs.packages" not in str(candidate.get("run", ""))
    build = step(workflow, "build", name="Build the cell")
    assert build["env"]["PACKAGES"] == "${{ inputs.packages }}"


@pytest.mark.parametrize("tiers,packages,ok", [
    ("", "", True), ("a", "", True), ("", "b", True), ("a", "b", False)])
def test_the_plan_job_refuses_tiers_with_packages(workflow, tiers, packages, ok):
    first = workflow["jobs"]["plan"]["steps"][0]
    assert first["env"] == {"TIERS": "${{ inputs.tiers }}", "PACKAGES": "${{ inputs.packages }}"}
    done = subprocess.run(["bash", "-c", first["run"]], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "TIERS": tiers, "PACKAGES": packages})
    assert (done.returncode == 0) is ok
    assert ("::error::" in done.stdout) is not ok


def test_a_named_leg_takes_and_leaves_no_shared_state(workflow):
    partial = next(s for s in workflow["jobs"]["build"]["steps"]
                   if (s.get("with") or {}).get("name") == "${{ matrix.id }}-partial")
    for skipped in (
        step(workflow, "build", id="restore"),
        step(workflow, "build", name="Resume from a previous attempt's partial output"),
        partial,
        step(workflow, "publish", name="Pull this cell's RPMs staged in ORAS"),
    ):
        # A conjunct, not one side of an `||`.
        terms = skipped["if"].removeprefix("${{").removesuffix("}}").split("&&")
        assert "inputs.packages == ''" in [t.strip() for t in terms], skipped


def test_the_empty_wave_error_names_packages(workflow):
    refuse = step(workflow, "build", name="Refuse an empty wave")
    assert refuse["env"]["INPUTS_PACKAGES"] == "${{ inputs.packages }}"
    assert "${INPUTS_PACKAGES}" in refuse["run"]
