"""A pull request builds the Hummingbird packages it changes, not the chain (#1520).

One changed recipe outside the canary tier used to select all 767 packages of
both Hummingbird lanes, about a day per pull request. With
--changed-packages-only the lane builds its canary tier plus exactly the
packages whose sources or build-order entries changed.

The file lists below are those of the pull requests that the issue names.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-package-factory.py"
RESOLVER = ROOT / "scripts" / "resolve-named-packages.py"
ORDER = "build-order-hummingbird-desktops.yml"
LANES = {"hummingbird-x86_64-canary", "hummingbird-aarch64-canary"}
CANARY = {"python-flit-core", "python-poetry-core", "python-trove-classifiers"}
SHARED = "scripts/plan-package-factory.py"

PR_1512 = """
SRPM-CHANGES.md
docs/HUMMINGBIRD-TARGET.md
mock/hummingbird-ci-aarch64.cfg
mock/hummingbird-ci.cfg
scripts/build-chain.sh
scripts/build_chain_inputs.py
scripts/lib/build-chain/mock.sh
scripts/lib/build-chain/podman.sh
scripts/report-failed-packages.py
src/xfce-wayland/xfce4-power-manager/xfce4-power-manager.spec
src/xfce-wayland/xfce4-settings/xfce4-settings.spec
src/xfce-wayland/xfdesktop/xfdesktop.spec
tests/test_build_chain_inputs.py
""".split()
PR_1516 = f"""
SRPM-CHANGES.md
{ORDER}
manifests/catalog.yaml
src/hummingbird/giflib/.gitignore
src/hummingbird/giflib/CMakeLists.txt
src/hummingbird/giflib/CVE-2026-26740.patch
src/hummingbird/giflib/getarg.patch
src/hummingbird/giflib/giflib.spec
src/hummingbird/giflib/sources
tests/test_the_first_fedora44_legs_taught_two_buildroot_gaps.py
""".split()
PR_1517 = f"""
SRPM-CHANGES.md
{ORDER}
docs/HUMMINGBIRD-TARGET.md
manifests/catalog.yaml
manifests/hummingbird-desktops.yaml
manifests/withdrawn-packages.yaml
scripts/build-chain.sh
src/hummingbird/libvorbis/libvorbis-mingw-sover.patch
src/hummingbird/libvorbis/libvorbis.spec
src/hummingbird/libvorbis/sources
src/hummingbird/ppp/ip-down
src/hummingbird/ppp/ppp.spec
src/hummingbird/ppp/sources
tests/test_hummingbird_aarch64_gnome_slice.py
""".split()


def tier(order: dict, name: str) -> dict:
    return next(t for t in order["tiers"] if t["name"] == name)


def replace(order: dict, name: str, **entry: str) -> None:
    """Give the package called ``name`` this build-order entry."""
    for candidate in order["tiers"]:
        for index, package in enumerate(candidate["packages"]):
            if package["path"].rsplit("/", 1)[-1] == name:
                candidate["packages"][index] = entry
                return
    raise AssertionError(f"{name} is not in {ORDER}")


def imported(name: str) -> dict:
    return {"path": f"src/hummingbird/{name}", "distgit": name}


def vendored(name: str) -> dict:
    return {"path": f"src/hummingbird/{name}"}


class Repo:
    """The real registry and build orders, committed as the base of a pull request."""

    def __init__(self, root: Path):
        self.root = root
        for path in ("manifests/package-builds.yaml", "manifests/package-factory.yaml",
                     *(p.name for p in ROOT.glob("build-order*.yml")), ".copr/build-order-gnome49.yml",
                     *(p.relative_to(ROOT) for p in ROOT.glob("src/xfce-wayland/*/*.spec"))):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes((ROOT / path).read_bytes())
        self.order = yaml.safe_load((ROOT / ORDER).read_text(encoding="utf-8"))
        # As on the base of those pull requests, whatever has merged since.
        for name in ("giflib", "ppp", "libvorbis"):
            replace(self.order, name, **imported(name))
        replace(self.order, "libfprint", path="src/deps/libfprint")
        self.write(self.order)
        self.git("init", "-q")
        self.base = self.commit()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self) -> str:
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "c")
        return self.git("rev-parse", "HEAD")

    def write(self, order: dict) -> None:
        (self.root / ORDER).write_text(yaml.safe_dump(order, sort_keys=False), encoding="utf-8")

    def edit(self, change) -> None:
        order = copy.deepcopy(self.order)
        change(order)
        self.write(order)

    def run(self, files, *, flags=("--canary-common", "--changed-packages-only"), base=None):
        changed = self.root / "changed.txt"
        changed.write_text("".join(f"{path}\n" for path in files), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(PLANNER), "--root", str(self.root), "--changed-files", str(changed),
             "--base", base or self.base, *flags], capture_output=True, text=True, cwd=ROOT)

    def plan(self, files, **kwargs) -> dict[str, dict]:
        """Every emitted cell of every shard, by id."""
        done = self.run(files, **kwargs)
        assert done.returncode == 0, done.stderr
        return {c["id"]: c for m in json.loads(done.stdout)["matrices"] for c in json.loads(m)["include"]}

    def lane(self, files, **kwargs) -> dict:
        """The x86_64 lane, after checking that both lanes are bounded alike."""
        cells = hummingbird(self.plan(files, **kwargs))
        assert set(cells) == LANES, "one bounded cell per architecture, no continuation"
        x86, arm = (cells[f"hummingbird-{arch}-canary"] for arch in ("x86_64", "aarch64"))
        assert x86["packages"] == arm["packages"]
        return x86


def hummingbird(cells: dict[str, dict]) -> dict[str, dict]:
    return {i: c for i, c in cells.items() if c["family"] == "hummingbird-desktops"}


def built(cell: dict) -> set[str]:
    return set(cell["packages"].split(","))


def assert_full_chain(cells: dict[str, dict]) -> None:
    lanes = hummingbird(cells)
    assert {"hummingbird-x86_64", "hummingbird-x86_64-c1", "hummingbird-aarch64"} <= set(lanes)
    assert not any(cell.get("packages") or cell["tiers"] for cell in lanes.values())


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def pr_1516(order):
    replace(order, "giflib", **vendored("giflib"))


def pr_1517(order):
    replace(order, "ppp", **vendored("ppp"))
    replace(order, "libvorbis", **vendored("libvorbis"))
    replace(order, "libfprint", **imported("libfprint"))


@pytest.mark.parametrize("files,change,expected", [
    (PR_1512, lambda order: None, {"xfce4-power-manager", "xfce4-settings", "xfdesktop"}),
    (PR_1516, pr_1516, {"giflib"}),
    (PR_1517, pr_1517, {"ppp", "libvorbis", "libfprint"}),
], ids=["1512", "1516", "1517"])
@pytest.mark.parametrize("extra", [(), (SHARED,), ("manifests/package-factory.yaml",),
                                   ("manifests/package-builds.yaml",),
                                   ("manifests/target-queues/gnome.yaml",)],
                         ids=["as filed", "shared code", "contract", "registry", "queue"])
def test_the_held_pull_requests_build_the_canary_and_their_packages(repo, files, change, expected, extra, tmp_path):
    for queue in ("manifests/target-queues/gnome.yaml",):
        (repo.root / queue).parent.mkdir(exist_ok=True)
        (repo.root / queue).write_bytes((ROOT / queue).read_bytes())
    base = repo.commit()
    repo.edit(change)
    lane = repo.lane([*files, *extra], base=base)
    # The repositories publish no XFCE library new enough for these specs.
    providers = set()
    if "xfdesktop" in expected:
        providers = {"xfce4-session", "libxfce4util", "libxfce4ui", "libxfce4windowing"}
    wanted = CANARY | expected | providers
    assert built(lane) == wanted
    assert set(lane["changed_packages"]) == expected
    assert not lane["tiers"], "the cell runner refuses PACKAGES together with TIERS"
    # The cell's own resolver accepts the list and keeps all of it.
    paths = tmp_path / "paths"
    done = subprocess.run([sys.executable, str(RESOLVER), "--build-order", str(repo.root / ORDER),
                           "--packages", lane["packages"], "--target", lane["target"],
                           "--paths-file", str(paths)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert {p.rsplit("/", 1)[-1] for p in paths.read_text().splitlines()} == wanted


SESSION = {"xfce4-session", "libxfce4util", "libxfce4ui"}


@pytest.mark.parametrize("name,providers", [
    ("xfdesktop", SESSION | {"libxfce4windowing"}),
    ("xfce4-panel", SESSION | {"libxfce4windowing"}),
    ("xfce4-session", SESSION),
    ("xfce4-settings", {"libxfce4ui"}),
    ("xfce4-power-manager", {"libxfce4ui"}),
])
def test_a_version_floor_on_our_own_spec_builds_that_provider_too(repo, name, providers):
    """Run 51737573688: No match for argument: xfce4-session-devel >= 4.21.2.

    The canary then failed in xfce4-session's meson on an older libxfce4util.
    """
    lane = repo.lane([f"src/xfce-wayland/{name}/{name}.spec"])
    assert built(lane) == CANARY | {name} | providers
    assert lane["changed_packages"] == [name]


def test_a_provider_added_for_a_floor_gets_its_own_build_with(repo):
    replace(repo.order, "libxfce4util",
            path="src/xfce-wayland/libxfce4util", build_with=["stoken"])
    repo.write(repo.order)
    base = repo.commit()
    lane = repo.lane(["src/xfce-wayland/xfce4-session/xfce4-session.spec"], base=base)
    assert built(lane) == CANARY | SESSION | {"stoken"}


def test_the_planner_log_names_the_changed_packages(repo):
    repo.edit(pr_1516)
    assert "hummingbird-x86_64: changed packages: giflib" in repo.run(PR_1516).stderr


def test_a_changed_package_no_build_order_lists_is_an_error(repo):
    lost = repo.root / "src/hummingbird/lost/lost.spec"
    lost.parent.mkdir(parents=True)
    lost.write_text("Name: lost\n", encoding="utf-8")
    done = repo.run([*PR_1512, "src/hummingbird/lost/lost.spec"])
    assert done.returncode == 2
    assert "src/hummingbird/lost" in done.stderr and not done.stdout


def test_removing_a_package_with_its_entry_is_not_an_error(repo):
    def remove(order):
        for t in order["tiers"]:
            t["packages"] = [p for p in t["packages"] if p["path"] != "src/hummingbird/stoken"]

    repo.edit(remove)
    lane = repo.lane([ORDER, "src/hummingbird/stoken/stoken.spec"])
    assert built(lane) == CANARY and lane["changed_packages"] == []


def test_another_familys_package_in_a_shared_directory_is_not_ours(repo):
    assert not hummingbird(repo.plan(["src/xfce-wayland/thunar/thunar.spec"]))


def test_a_moved_and_an_added_entry_are_built(repo):
    def change(order):
        source = next(t for t in order["tiers"] if imported("giflib") in t["packages"])
        source["packages"].remove(imported("giflib"))
        order["tiers"][-1]["packages"] += [imported("giflib"), imported("new")]

    repo.edit(change)
    assert built(repo.lane([ORDER])) == CANARY | {"giflib", "new"}


def test_a_changed_package_is_built_with_what_its_entry_names(repo):
    """f44's ffmpeg needs a samba that no repository carries, so the lane that
    builds ffmpeg has to build samba first (#1252)."""
    def change(order):
        replace(order, "ffmpeg", **imported("ffmpeg"), build_with=["samba"])
        replace(order, "samba", **imported("samba"), build_with=["giflib"])

    replace(repo.order, "ffmpeg", **imported("ffmpeg"))
    replace(repo.order, "samba", **imported("samba"))
    repo.write(repo.order)
    repo.base = repo.commit()
    repo.edit(change)
    assert built(repo.lane([ORDER])) == CANARY | {"ffmpeg", "samba", "giflib"}
    repo.order = yaml.safe_load((repo.root / ORDER).read_text(encoding="utf-8"))
    repo.base = repo.commit()
    lane = repo.lane(["src/hummingbird/ffmpeg/ffmpeg.spec"])
    assert built(lane) == CANARY | {"ffmpeg", "samba", "giflib"}, "transitively"


@pytest.mark.parametrize("change", [
    lambda order: order.update(target="hummingbird-next"),
    lambda order: order["tiers"].reverse(),
    lambda order: order["tiers"].append({"name": "local-99", "packages": [imported("new")]}),
    lambda order: order["tiers"][-1].update(name="renamed"),
], ids=["target", "tier order", "new tier", "renamed tier"])
@pytest.mark.parametrize("extra", [(), (SHARED,)], ids=["alone", "shared code"])
def test_a_change_beyond_package_entries_builds_the_full_chain(repo, change, extra):
    repo.edit(change)
    assert_full_chain(repo.plan([ORDER, *extra]))


def test_an_unreadable_base_builds_the_full_chain(repo):
    repo.edit(pr_1516)
    assert_full_chain(repo.plan(PR_1516, base="0" * 40))


@pytest.mark.parametrize("flags", [(), ("--canary-common",)], ids=["schedule", "push"])
def test_only_a_pull_request_is_bounded_to_packages(repo, flags):
    repo.edit(pr_1516)
    assert_full_chain(repo.plan(PR_1516, flags=flags))


def test_an_added_bootstrap_tier_still_builds_that_tier(repo):
    def add(order):
        at = next(i for i, t in enumerate(order["tiers"]) if not t["name"].startswith("bootstrap-"))
        order["tiers"].insert(at, {"name": "bootstrap-99", "packages": [imported("new")]})

    repo.edit(add)
    lanes = hummingbird(repo.plan([ORDER]))
    assert set(lanes) == LANES
    assert lanes["hummingbird-x86_64-canary"]["tiers"] == "bootstrap-00,bootstrap-99"


def test_the_identity_covers_the_exact_package_list(repo):
    def identity(files):
        return repo.lane(files)["base_id"]

    settings, desktop = PR_1512[-3], PR_1512[-2]
    ids = {identity([settings]), identity([desktop]), identity([settings, desktop])}
    before = identity(["src/hummingbird/giflib/giflib.spec"])
    repo.edit(pr_1516)
    ids |= {before, identity(["src/hummingbird/giflib/giflib.spec"])}
    assert len(ids) == 5, "another list, or another entry for the same name, is another result"
    assert not ids & {"hummingbird-x86_64", "hummingbird-x86_64-canary"}


def test_a_bounded_lane_that_runs_out_of_time_fails(repo):
    """It has no continuation, so deferred packages would otherwise pass unbuilt."""
    assert repo.lane(PR_1512)["single_attempt"] is True


def test_other_families_keep_their_selection(repo):
    files = [*PR_1512, "src/deps/gtkgreet/gtkgreet.spec", "src/gnome-51/nautilus/nautilus.spec"]
    bounded, before = repo.plan(files), repo.plan(files, flags=("--canary-common",))
    for cells in (bounded, before):
        for name in hummingbird(cells):
            del cells[name]
    assert bounded == before and "xfce-el10-x86_64" in bounded


def test_the_workflow_bounds_pull_requests_only_and_passes_the_list():
    factory = (ROOT / ".github/workflows/package-factory.yml").read_text(encoding="utf-8")
    block = factory.split('if [ "$EVENT_NAME" = pull_request ]; then\n', 1)[1].split("\n          fi\n", 1)[0]
    assert factory.count("--changed-packages-only") == block.count("--changed-packages-only") == 1
    cell = yaml.safe_load((ROOT / ".github/workflows/package-factory-cell.yml").read_text(encoding="utf-8"))
    build = next(s for s in cell["jobs"]["build"]["steps"] if s.get("id") == "build")
    assert build["env"]["PACKAGES"] == "${{ matrix.packages }}"
