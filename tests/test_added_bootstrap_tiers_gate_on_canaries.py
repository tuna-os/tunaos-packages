"""A pull request that only adds bootstrap packages builds those tiers (#1308).

Any edit to a cell's own build order used to select its full chain on the pull
request gate. For Hummingbird that is about 570 packages, which cannot finish
green there and says nothing about the packages added. With shared code in the
same diff the opposite happened: only the canary tier ran, so the added packages
were never built before merge (#1475).

The gate now builds the canary tier plus the bootstrap tiers that gained
packages, and only when the comparison with --base proves nothing else moved.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-package-factory.py"
SPEC = importlib.util.spec_from_file_location("planner_added_tiers", PLANNER)
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)

SHARED = "scripts/plan-package-factory.py"


def pkg(name: str) -> dict:
    return {"path": f"src/chain/{name}", "distgit": name}


BASE = {
    "target": "el10",
    "tiers": [
        {"name": "bootstrap-00", "packages": [pkg("a"), pkg("b")]},
        {"name": "bootstrap-01", "packages": [pkg("c"), pkg("d")]},
        {"name": "layer-00", "packages": [pkg("e"), pkg("f")]},
    ],
}


def tier(order: dict, name: str) -> dict:
    return next(t for t in order["tiers"] if t["name"] == name)


def add_tier(order: dict) -> None:
    order["tiers"].insert(2, {"name": "bootstrap-02", "packages": [pkg("new")]})


class Repo:
    def __init__(self, root: Path):
        self.root = root
        (root / "manifests").mkdir()
        (root / "packages").mkdir()
        (root / "manifests/package-factory.yaml").write_text(
            "targets:\n  el10: {format: rpm, architectures: [x86_64], probe_image: example/el@sha256:abc}\n")
        row = {"target": "el10", "architecture": "x86_64", "image": "image", "mock_config": "mock",
               "canary_tiers": "bootstrap-00"}
        (root / "manifests/package-builds.yaml").write_text(yaml.safe_dump({"native_builds": [
            # Shares the chain's coordinate and sorts first, so canary_cells()
            # keeps this one and collapses the chain into it.
            {"id": "another", "manifest": "another.yml", "source_paths": ["src/another/"], **row},
            {"id": "chain", "manifest": "chain.yml", "source_paths": ["src/chain/"], **row},
        ]}))
        (root / "another.yml").write_text(yaml.safe_dump(
            {"tiers": [{"name": "bootstrap-00", "packages": [{"path": "src/another/x"}]}]}))
        self.write(BASE)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, order: dict) -> None:
        (self.root / "chain.yml").write_text(yaml.safe_dump(order, sort_keys=False))

    def edit(self, change) -> None:
        order = copy.deepcopy(BASE)
        change(order)
        self.write(order)

    def plan(self, *extra: str, base: str | None = "", canary: bool = True) -> dict[str, dict]:
        """Every emitted cell of every shard, by id."""
        changed = self.root / "changed.txt"
        changed.write_text("\n".join(("chain.yml", *extra)) + "\n")
        cmd = [sys.executable, str(PLANNER), "--root", str(self.root), "--changed-files", str(changed)]
        if canary:
            cmd.append("--canary-common")
        if base is not None:
            cmd += ["--base", base or self.base]
        done = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr
        return {c["id"]: c for m in json.loads(done.stdout)["matrices"] for c in json.loads(m)["include"]}


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def assert_full_chain(cells: dict[str, dict]) -> None:
    assert set(cells) == {"chain", "chain-c1", "chain-c2"}
    assert not cells["chain"]["tiers"]


def test_an_added_bootstrap_tier_builds_the_canary_plus_that_tier(repo):
    repo.edit(add_tier)
    cells = repo.plan()
    assert set(cells) == {"chain-canary"}, "one bounded cell and no continuation shards"
    assert cells["chain-canary"]["tiers"] == "bootstrap-00,bootstrap-02"


def add_to(name: str, package: str):
    return lambda order: tier(order, name)["packages"].append(pkg(package))


def identity(repo, change, *extra: str) -> str:
    repo.edit(change)
    return repo.plan(*extra)["chain-canary"]["base_id"]


@pytest.mark.parametrize("extra", [(), (SHARED,)], ids=["manifest only", "with shared code"])
@pytest.mark.parametrize("name", ["bootstrap-00", "bootstrap-01"])
def test_the_identity_follows_the_packages_not_only_the_tier_names(repo, name, extra):
    """The action key omits `tiers` and the build order's package list, so the
    identity must carry both: otherwise a second package added to the same tier
    restores the first one's result and passes without being built. The canary
    tier is no exception, because every shared-code run caches the plain canary."""
    first = identity(repo, add_to(name, "new"), *extra)
    second = identity(repo, add_to(name, "other"), *extra)

    def both(order):
        add_to(name, "new")(order)
        add_to(name, "other")(order)
    grown = identity(repo, both, *extra)
    assert len({first, second, grown, "chain", "chain-canary"}) == 5
    assert all(i.startswith(f"chain-canary-{name}-") for i in (first, second, grown))
    assert identity(repo, add_to(name, "new"), *extra) == first, "the same packages reuse the same result"


def test_the_identity_covers_the_canary_tier_built_beside_the_added_one(repo):
    """The bounded cell builds both tiers, so a change in either is a new result."""
    def both(order):
        add_tier(order)
        add_to("bootstrap-00", "other")(order)
    assert identity(repo, add_tier) != identity(repo, both)


def test_the_identity_ignores_tiers_the_cell_does_not_build(repo):
    """A layer edit merged in between must not throw away a valid result."""
    before = identity(repo, add_tier)
    moved = copy.deepcopy(BASE)
    add_to("layer-00", "later")(moved)
    repo.write(moved)
    repo.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qam", "layer")
    add_tier(moved)
    repo.write(moved)
    assert repo.plan(base=repo.git("rev-parse", "HEAD"))["chain-canary"]["base_id"] == before


@pytest.mark.parametrize("shared", [SHARED, "scripts/tideforge.py"])
def test_shared_code_in_the_same_diff_keeps_the_added_tier(repo, shared):
    """canary_cells() collapses `chain` into `another`; it must come back."""
    repo.edit(add_tier)
    cells = repo.plan(shared)
    assert set(cells) == {"another-canary", "chain-canary"}
    assert cells["chain-canary"]["tiers"] == "bootstrap-00,bootstrap-02"
    assert cells["chain-canary"]["base_id"].startswith("chain-canary-bootstrap-02-")
    assert cells["another-canary"]["tiers"] == "bootstrap-00"


def test_a_renderer_script_in_the_same_diff_keeps_the_added_tier(repo):
    repo.edit(add_tier)
    cells = repo.plan("scripts/build-chain.sh")
    assert cells["chain-canary"]["tiers"] == "bootstrap-00,bootstrap-02"
    assert not any(c["id"].endswith("-c1") for c in cells.values())


def test_tiers_are_listed_in_manifest_order_without_duplicates(repo):
    def change(order):
        order["tiers"].insert(0, {"name": "bootstrap-early", "packages": [pkg("new")]})
        tier(order, "bootstrap-00")["packages"].append(pkg("new2"))
        tier(order, "bootstrap-01")["packages"].insert(1, pkg("new3"))
    repo.edit(change)
    assert repo.plan()["chain-canary"]["tiers"] == "bootstrap-early,bootstrap-00,bootstrap-01"


def test_a_package_added_to_the_canary_tier_needs_only_the_canary(repo):
    repo.edit(lambda o: tier(o, "bootstrap-00")["packages"].append(pkg("new")))
    cell = repo.plan()["chain-canary"]
    assert cell["tiers"] == "bootstrap-00"
    assert cell["base_id"] != "chain-canary", "it could restore a result that predates the package"


@pytest.mark.parametrize("source", ["src/chain/new/new.spec", "src/chain/a/a.spec"])
def test_a_changed_source_the_bounded_cell_builds_stays_bounded(repo, source):
    repo.edit(add_tier)
    assert repo.plan(source)["chain-canary"]["tiers"] == "bootstrap-00,bootstrap-02"


def test_a_changed_source_in_a_later_tier_builds_the_full_chain(repo):
    repo.edit(add_tier)
    assert_full_chain(repo.plan("src/chain/e/e.spec"))


def remove(order):
    add_tier(order)
    tier(order, "layer-00")["packages"].pop()


def move_between_tiers(order):
    add_tier(order)
    tier(order, "bootstrap-02")["packages"].append(tier(order, "layer-00")["packages"].pop())


def move_within_tier(order):
    add_tier(order)
    tier(order, "bootstrap-01")["packages"].reverse()


def edit_entry(order):
    add_tier(order)
    tier(order, "layer-00")["packages"][0]["build_tool"] = True


def edit_tier_key(order):
    add_tier(order)
    tier(order, "layer-00")["note"] = "changed"


def edit_top_level(order):
    add_tier(order)
    order["target"] = "other"


def reorder_tiers(order):
    add_tier(order)
    order["tiers"].reverse()


def remove_tier(order):
    add_tier(order)
    order["tiers"].pop()


def add_to_layer(order):
    tier(order, "layer-00")["packages"].append(pkg("new"))


def add_to_layer_and_bootstrap(order):
    add_tier(order)
    add_to_layer(order)


def add_layer_tier(order):
    order["tiers"].append({"name": "layer-01", "packages": [pkg("new")]})


@pytest.mark.parametrize("change", [
    remove, move_between_tiers, move_within_tier, edit_entry, edit_tier_key, edit_top_level,
    reorder_tiers, remove_tier, add_to_layer, add_to_layer_and_bootstrap, add_layer_tier,
    lambda order: None,
], ids=lambda f: f.__name__.strip("<>"))
def test_any_other_manifest_edit_builds_the_full_chain(repo, change):
    repo.edit(change)
    assert_full_chain(repo.plan())


@pytest.mark.parametrize("base", [None, "0" * 40], ids=["no --base", "unreadable --base"])
def test_a_missing_base_builds_the_full_chain(repo, base):
    repo.edit(add_tier)
    assert_full_chain(repo.plan(base=base))


def test_a_manifest_new_since_the_base_builds_the_full_chain(repo):
    repo.git("rm", "-q", "--cached", "chain.yml")
    repo.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "gone")
    repo.edit(add_tier)
    assert_full_chain(repo.plan(base=repo.git("rev-parse", "HEAD")))


def test_without_canary_common_the_full_chain_builds(repo):
    """Schedule, publish and dispatch runs never pass it."""
    repo.edit(add_tier)
    assert_full_chain(repo.plan(canary=False))
    shared = repo.plan(SHARED, canary=False)
    assert not shared["chain"]["tiers"] and not shared["another"]["tiers"]


def test_an_extended_cell_keeps_its_consumer_bindings():
    """Bindings are keyed by the registered id, which base_id no longer is."""
    row = {"targetKey": "k", "target": "el10", "sourceRevision": "r", "contractDigest": "c",
           "baseDigest": "b", "baseReference": "f", "approvedSources": []}
    report = {"dependencyCells": {"dependent": ["chain"]}, "consumers": [row], "cellBindings": {"chain": ["k"]}}
    extended = {"id": "chain-canary", "base_id": "chain-canary-bootstrap-02"}
    bound = {c["id"]: c for c in planner.bind_consumer_cells(
        [{"id": "chain"}, {"id": "dependent"}], [extended], report)}
    assert set(bound) == {"chain-canary", "dependent"}
    assert bound["chain-canary"]["consumer_bindings"][0]["sourceRevision"] == "r"
