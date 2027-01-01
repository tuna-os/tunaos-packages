from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "planner", ROOT / "scripts" / "plan-package-factory.py"
)
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)


def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / "manifests").mkdir()
    (tmp_path / "packages" / "demo").mkdir(parents=True)
    (tmp_path / "manifests" / "package-factory.yaml").write_text(
        "targets:\n"
        "  el10: {format: rpm, architectures: [x86_64], probe_image: example/el@sha256:abc}\n"
        "  debian: {format: deb, architectures: [amd64], probe_image: example/deb@sha256:def}\n"
        "dependency_catalog:\n"
        "  cmake: {el10: [cmake], debian: [cmake]}\n"
        "  rust: {el10: [rust], debian: [rustc]}\n"
    )
    (tmp_path / "manifests" / "package-builds.yaml").write_text(
        "native_builds:\n"
        "- {id: gnome, target: el10, architecture: x86_64, image: image, manifest: order.yml, mock_config: mock, source_paths: [src/gnome/]}\n"
    )
    (tmp_path / "packages" / "demo" / "package.yaml").write_text(
        "name: demo\nci: {canary: true}\ndependencies: {build: {capabilities: [cmake]}}\ntargets: [el10, debian]\n"
    )
    (tmp_path / "order.yml").write_text("tiers: []\n")
    return tmp_path


def test_recipe_change_selects_only_that_recipes_targets(tmp_path):
    root = repo(tmp_path)
    cells = planner.all_cells(root)
    selected = planner.select_cells(cells, ["packages/demo/package.yaml"])
    assert {(cell["package"], cell["target"]) for cell in selected} == {
        ("demo", "el10"), ("demo", "debian")
    }


def test_debian_renderer_change_does_not_select_rpm_or_native(tmp_path):
    root = repo(tmp_path)
    selected = planner.select_cells(planner.all_cells(root), ["scripts/assemble-deb-source-tree.py"])
    assert {cell["format"] for cell in selected} == {"deb"}


def test_backports_script_change_selects_deb_cells_including_trixie(tmp_path):
    root = repo(tmp_path)
    factory = root / "manifests" / "package-factory.yaml"
    factory.write_text(factory.read_text().replace(
        "dependency_catalog:\n",
        "  trixie: {format: deb, architectures: [amd64], probe_image: example/trixie@sha256:fed}\n"
        "dependency_catalog:\n",
    ).replace("debian: [cmake]}", "debian: [cmake], trixie: [cmake]}"))
    recipe = root / "packages" / "demo" / "package.yaml"
    recipe.write_text(recipe.read_text().replace("[el10, debian]", "[el10, trixie]"))
    selected = planner.select_cells(planner.all_cells(root), ["scripts/enable-deb-backports.sh"])
    assert {cell["format"] for cell in selected} == {"deb"}
    assert "trixie" in {cell["target"] for cell in selected}


def test_native_build_chain_change_does_not_select_tideforge_rpm(tmp_path):
    root = repo(tmp_path)
    selected = planner.select_cells(planner.all_cells(root), ["scripts/build-chain.sh"])
    assert [cell["engine"] for cell in selected] == ["build-chain"]

def test_planner_change_is_a_shared_input():
    assert planner.affected_formats({"scripts/plan-package-factory.py"}) is None


def test_shared_recipe_architecture_validation_selects_shared_build_inputs(tmp_path):
    cells = planner.all_cells(repo(tmp_path))
    assert planner.affected_formats({"scripts/factory_contract.py"}) is None
    assert planner.select_cells(cells, ["scripts/factory_contract.py"]) == cells


def test_native_source_change_selects_only_its_queue(tmp_path):
    root = repo(tmp_path)
    selected = planner.select_cells(planner.all_cells(root), ["src/gnome/mutter/mutter.spec"])
    assert [cell["id"] for cell in selected] == ["gnome"]

def test_unlisted_native_source_cleanup_does_not_select_family(tmp_path):
    root = repo(tmp_path)
    (root / "order.yml").write_text(
        "tiers:\n"
        "- name: base\n"
        "  packages:\n"
        "  - path: src/gnome/real\n"
    )
    cells = planner.all_cells(root)
    assert planner.select_cells(
        cells, ["src/gnome/dead/dead.spec"], root=root
    ) == []
    assert [cell["id"] for cell in planner.select_cells(
        cells, ["src/gnome/real/real.spec"], root=root
    )] == ["gnome"]


def test_unrelated_change_selects_nothing(tmp_path):
    root = repo(tmp_path)
    assert planner.select_cells(planner.all_cells(root), ["README.md"]) == []


def test_factory_contract_change_fails_toward_building_everything(tmp_path):
    root = repo(tmp_path)
    cells = planner.all_cells(root)
    assert planner.select_cells(cells, ["manifests/package-factory.yaml"]) == cells


def test_factory_contract_change_selects_only_changed_target(tmp_path):
    root = repo(tmp_path)
    cells = planner.all_cells(root)
    selected = planner.select_cells(
        cells,
        ["manifests/package-factory.yaml"],
        changed_targets={"debian"},
    )
    assert {cell["target"] for cell in selected} == {"debian"}


def test_native_registry_change_selects_only_changed_row(tmp_path):
    root = repo(tmp_path)
    cells = planner.all_cells(root)
    selected = planner.select_cells(
        cells,
        ["manifests/package-builds.yaml"],
        changed_native_ids={"gnome"},
    )
    assert [cell["id"] for cell in selected] == ["gnome"]


SHARED_EDITS = [
    "manifests/package-factory.yaml",
    "manifests/package-builds.yaml",
    "scripts/plan-package-factory.py",
]


def two_chains(tmp_path: pathlib.Path) -> pathlib.Path:
    """Two chains on one contract, so a canary run keeps only one of them."""
    root = repo(tmp_path)
    (root / "order.yml").write_text(
        "tiers: [{name: base, packages: [{path: src/gnome/tool}]}, {name: apps, packages: [{path: src/gnome/demo}]}]\n")
    registry = root / "manifests" / "package-builds.yaml"
    row = registry.read_text().splitlines()[1].replace("source_paths:", "canary_tiers: base, source_paths:")
    registry.write_text("native_builds:\n" + row.replace("id: gnome", "id: first") + "\n" + row + "\n")
    return root


def chains_beside(root: pathlib.Path, *paths: str, canary_common: bool = True) -> list[tuple[str, str]]:
    cells = [cell for cell in planner.all_cells(root) if cell["engine"] == "build-chain"]
    selected = planner.select_cells(cells, list(paths), canary_common=canary_common, root=root,
                                    changed_native_ids=set(), changed_targets=set())
    return sorted((cell["id"], cell["tiers"]) for cell in selected)


@pytest.mark.parametrize("beside", SHARED_EDITS)
@pytest.mark.parametrize("changed, expected", [
    # A later tier: the whole chain.
    ("src/gnome/demo/demo.spec", [("first", ""), ("gnome", "")]),
    # A canary tier: the bounded cell of every chain that owns the package.
    ("src/gnome/tool/tool.spec", [("first-canary", "base"), ("gnome-canary", "base")]),
    # The build order itself.
    ("order.yml", [("first", ""), ("gnome", "")]),
])
def test_a_changed_chain_source_builds_beside_a_shared_edit(tmp_path, beside, changed, expected):
    """A registry, contract or shared-code edit must not drop a changed chain.

    Any of them beside a gnome51 change could deselect gnome51 cells, so the
    gate would have passed without building the changed package (#1522).
    """
    root = two_chains(tmp_path)

    assert chains_beside(root, beside, changed) == expected
    # The shared edit alone keeps its own selection.
    assert ("gnome", "") not in chains_beside(root, beside)
    assert ("gnome-canary", "base") not in chains_beside(root, beside)


@pytest.mark.parametrize("beside", SHARED_EDITS[:2])
def test_a_push_builds_the_whole_changed_chain_beside_a_shared_edit(tmp_path, beside):
    root = two_chains(tmp_path)

    selected = chains_beside(root, beside, "src/gnome/tool/tool.spec", canary_common=False)

    assert selected == [("first", ""), ("gnome", "")]


@pytest.mark.parametrize("beside", SHARED_EDITS)
def test_added_bootstrap_packages_build_beside_a_shared_edit(tmp_path, beside):
    """The bounded cell of an extended build order is that chain's own change."""
    root = two_chains(tmp_path)
    cells = [cell for cell in planner.all_cells(root) if cell["engine"] == "build-chain"]

    selected = planner.select_cells(
        cells, [beside, "order.yml"], canary_common=True, root=root,
        added_tiers={"order.yml": ["apps"]}, changed_native_ids=set(), changed_targets=set())

    assert sorted((cell["id"], cell["tiers"]) for cell in selected) == [
        ("first-canary", "base,apps"), ("gnome-canary", "base,apps")]


@pytest.mark.parametrize("native_ids, expected", [
    ({"gnome"}, ["gnome"]),
    # Unreadable rows: everything.
    (None, ["first", "gnome"]),
])
def test_registry_rows_build_beside_a_factory_contract_edit(tmp_path, native_ids, expected):
    root = two_chains(tmp_path)
    cells = [cell for cell in planner.all_cells(root) if cell["engine"] == "build-chain"]

    selected = planner.select_cells(
        cells, ["manifests/package-factory.yaml", "manifests/package-builds.yaml"],
        canary_common=True, root=root, changed_native_ids=native_ids, changed_targets=set())

    assert sorted(cell["id"] for cell in selected) == expected


@pytest.mark.parametrize("beside", SHARED_EDITS)
def test_a_changed_recipe_builds_beside_a_shared_edit(tmp_path, beside):
    root = repo(tmp_path)

    selected = planner.select_cells(
        planner.all_cells(root), [beside, "packages/demo/package.yaml"], canary_common=True,
        root=root, changed_native_ids=set(), changed_targets=set())

    assert {cell["target"] for cell in selected if cell.get("package") == "demo"} == {"el10", "debian"}


def test_dependency_catalog_change_selects_only_consumers_and_target(tmp_path):
    root = repo(tmp_path)
    cells = planner.all_cells(root)
    selected = planner.select_cells(
        cells,
        ["manifests/package-factory.yaml"],
        changed_targets=set(),
        changed_capabilities={("cmake", "debian")},
    )
    assert [(cell["package"], cell["target"]) for cell in selected] == [("demo", "debian")]


def test_unused_dependency_catalog_change_selects_nothing(tmp_path):
    root = repo(tmp_path)
    selected = planner.select_cells(
        planner.all_cells(root),
        ["manifests/package-factory.yaml"],
        changed_targets=set(),
        changed_capabilities={("rust", "el10")},
    )
    assert selected == []


def test_recipe_changed_with_the_catalog_still_builds_every_target(tmp_path):
    # A new target lands as a catalog mapping plus the recipe that uses it;
    # the recipe's other targets must gate too, not only the remapped one.
    root = repo(tmp_path)
    selected = planner.select_cells(
        planner.all_cells(root),
        ["manifests/package-factory.yaml", "packages/demo/package.yaml"],
        changed_targets=set(),
        changed_capabilities={("cmake", "debian")},
    )
    assert {(cell["package"], cell["target"]) for cell in selected} == {
        ("demo", "el10"), ("demo", "debian")
    }


def test_every_matrix_row_has_the_same_schema(tmp_path):
    cells = planner.all_cells(repo(tmp_path))
    assert len({tuple(sorted(cell)) for cell in cells}) == 1


def test_selector_is_data_driven(tmp_path):
    cells = planner.all_cells(repo(tmp_path))
    assert {cell["target"] for cell in planner.select_by(cells, "target=debian")} == {"debian"}
    assert [cell["id"] for cell in planner.select_by(cells, "family=native")] == ["gnome"]
    assert {cell["engine"] for cell in planner.select_by(cells, "track=stable")} == {"tideforge", "build-chain"}


def test_shared_executor_pr_uses_contract_canaries(tmp_path):
    cells = planner.all_cells(repo(tmp_path))
    selected = planner.select_cells(
        cells,
        ["scripts/run-package-factory-cell.sh"],
        canary_common=True,
    )
    coordinates = {
        (cell["engine"], cell["target"], cell["format"], cell["architecture"])
        for cell in cells
    }
    assert len(selected) == len(coordinates)
    assert {
        (cell["engine"], cell["target"], cell["format"], cell["architecture"])
        for cell in selected
    } == coordinates


def test_explicit_canary_wins_over_alphabetical_order(tmp_path):
    root = repo(tmp_path)
    other = root / "packages" / "aaa" / "package.yaml"
    other.parent.mkdir()
    other.write_text("name: aaa\ntargets: [el10, debian]\n")
    selected = planner.canary_cells(planner.all_cells(root))
    tideforge = [cell for cell in selected if cell["engine"] == "tideforge"]
    assert {cell["package"] for cell in tideforge} == {"demo"}


def test_recipe_changed_with_shared_code_still_builds_its_cells(tmp_path):
    # The canary for each contract covers the shared code; it does not cover
    # a recipe that changed in the same diff and is not the canary.
    root = repo(tmp_path)
    other = root / "packages" / "aaa" / "package.yaml"
    other.parent.mkdir()
    other.write_text("name: aaa\ntargets: [el10, debian]\n")
    selected = planner.select_cells(
        planner.all_cells(root),
        ["scripts/tideforge.py", "packages/aaa/package.yaml"],
        canary_common=True,
    )
    tideforge = [(cell["package"], cell["target"]) for cell in selected if cell["engine"] == "tideforge"]
    assert sorted(tideforge) == [("aaa", "debian"), ("aaa", "el10"), ("demo", "debian"), ("demo", "el10")]
    assert len({cell["id"] for cell in selected}) == len(selected)


def test_renderer_backend_pr_uses_the_canaries_of_its_format(tmp_path):
    # Run 51111122523: a backends/rpm.py edit put every RPM recipe in the
    # rotation, which picked Alma cells whose toolchain is not published yet.
    root = repo(tmp_path)
    other = root / "packages" / "aaa" / "package.yaml"
    other.parent.mkdir()
    other.write_text("name: aaa\ntargets: [el10, debian]\n")
    cells = planner.all_cells(root)
    backend = "scripts/tideforge_compiler/backends/rpm.py"

    selected = planner.select_cells(cells, [backend], canary_common=True)
    assert selected == [cell for cell in planner.canary_cells(cells) if cell["format"] == "rpm"]
    assert {cell["package"] for cell in selected if cell["engine"] == "tideforge"} == {"demo"}

    # A recipe or native source changed in the same diff still builds all its cells.
    selected = planner.select_cells(
        cells,
        [backend, "packages/aaa/package.yaml", "src/gnome/mutter/mutter.spec"],
        canary_common=True,
    )
    ids = [cell["id"] for cell in selected]
    assert len(ids) == len(set(ids))
    assert {(cell["package"], cell["target"]) for cell in selected if cell["engine"] == "tideforge"} == {
        ("aaa", "debian"), ("aaa", "el10"), ("demo", "el10")
    }
    assert "gnome" in ids

    # A format script beside it still selects every cell of its own format.
    selected = planner.select_cells(
        cells, [backend, "scripts/assemble-deb-source-tree.py"], canary_common=True
    )
    assert {cell["id"] for cell in cells if cell["format"] == "deb"} <= {cell["id"] for cell in selected}

    # Runs that do not ask for canaries keep the whole format.
    assert planner.select_cells(cells, [backend]) == [cell for cell in cells if cell["format"] == "rpm"]


def test_native_canary_scope_has_a_distinct_identity(tmp_path):
    root = repo(tmp_path)
    registry = root / "manifests" / "package-builds.yaml"
    registry.write_text(registry.read_text().replace("source_paths: [src/gnome/]", "source_paths: [src/gnome/], canary_tiers: base"))
    selected = planner.canary_cells(planner.all_cells(root))
    native = next(cell for cell in selected if cell["engine"] == "build-chain")
    assert native["id"] == "gnome-canary"
    assert native["tiers"] == "base"


def test_shared_executor_dominates_a_simultaneous_target_contract_change(tmp_path):
    cells = planner.all_cells(repo(tmp_path))
    selected = planner.select_cells(
        cells,
        ["scripts/run-package-factory-cell.sh", "manifests/package-factory.yaml"],
        changed_targets={"debian"},
        canary_common=True,
    )
    assert {cell["target"] for cell in selected} == {"el10", "debian"}


def test_published_index_reproves_wherever_a_buildroot_reads_it():
    """This assertion USED to say the opposite for deb, and the reversal is
    the point.

    published_index was treated as measurement-only for deb because the deb
    pipeline did not read it — run 32397627179 is the incident behind that:
    declaring a served apt index re-planned every deb cell and the change was
    blocked by the family's pre-existing breakage.

    But deb ignored the index because of a GAP, not by design: the deb
    container was never passed PUBLISHED_INDEX, so any recipe whose
    BuildRequires are themselves factory-built was unsatisfiable. #476 closed
    that. The index is now a real build input for deb, so changing it MUST
    re-prove those cells — reusing a deb built against a different package
    universe is exactly the silent failure the contract exists to prevent.

    The cost named in the old docstring is real and returns: a deb index
    change now re-plans deb cells, and a broken family blocks it. That is the
    correct trade once the index can change what gets built.

    Arch is unchanged: pkg.tar.zst still has no equivalent source.
    """
    for fmt, url in (("deb", "https://repo.example/tideforge/ubuntu/"),
                     ("rpm", "https://repo.example/repo/10/x86_64/")):
        old = {"format": fmt}
        new = {"format": fmt, "published_index": {"amd64": url}}
        assert planner._pipeline_view(old) != planner._pipeline_view(new), fmt

    old_arch = {"format": "pkg.tar.zst"}
    new_arch = {"format": "pkg.tar.zst",
                "published_index": {"x86_64": "https://repo.example/pacman/"}}
    assert planner._pipeline_view(old_arch) == planner._pipeline_view(new_arch)


def test_recipe_architecture_admission_keeps_other_recipes_and_targets(tmp_path):
    root = repo(tmp_path)
    factory = root / "manifests/package-factory.yaml"
    data = planner.load_yaml(factory)
    data["targets"]["arch"] = {
        "format": "pkg.tar.zst", "architectures": ["x86_64", "aarch64"],
        "probe_image": "example/arch@sha256:abc",
    }
    factory.write_text(planner.yaml.safe_dump(data))
    demo = root / "packages/demo/package.yaml"
    demo.write_text("name: demo\ntargets: [arch]\n")
    gdm = root / "packages/gdm/package.yaml"
    gdm.parent.mkdir()
    gdm.write_text(
        "name: gdm\ntargets: [arch, debian]\narchitectures: {arch: [x86_64]}\n"
    )
    cells = planner.tideforge_cells(root)
    assert [(cell["package"], cell["target"], cell["architecture"]) for cell in cells] == [
        ("demo", "arch", "x86_64"), ("demo", "arch", "aarch64"),
        ("gdm", "arch", "x86_64"), ("gdm", "debian", "amd64"),
    ]


def test_native_input_inventory_covers_the_scripts_the_chain_runs():
    assert planner.touches_native_inputs({"scripts/parse-build-order.py"})
    assert planner.touches_native_inputs({"scripts/extract-buildroot-manifest.py"})


def test_distgit_importer_remains_scoped_to_cells_that_declare_it():
    assert not planner.touches_native_inputs({"scripts/import-fedora-distgit.py"})
    assert planner.build_chain_inputs.touches_distgit({"scripts/import-fedora-distgit.py"})


# A recipe diff that only adds a target builds only that target. PR #1486 added
# `eln` to three recipes and planned 48 cells; the 24 that failed were all on
# targets it did not change (#1489).
OLD_RECIPE = """\
name: demo
dependencies:
  build:
    capabilities: [cmake]
    targets: {debian: [libfoo-dev]}
targets: [debian]
"""
EL10_ADDED = OLD_RECIPE.replace("{debian:", "{el10: [foo-devel], debian:").replace("[debian]", "[el10, debian]")
CATALOG = "manifests/package-factory.yaml"


def commit(root: pathlib.Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base", "--no-gpg-sign")
    return git("rev-parse", "HEAD")


def planned(root: pathlib.Path, base: str, *changed: str) -> set[str]:
    """Targets of the demo cells the planner emits for a pull request."""
    changed_files = root / "changed.txt"
    changed_files.write_text("\n".join(changed) + "\n")
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/plan-package-factory.py"), "--root", str(root),
         "--changed-files", str(changed_files), "--base", base, "--canary-common"],
        capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    cells = json.loads(completed.stdout)["selection_inventory"]
    return {cell["target"] for cell in cells if cell["package"] == "demo"}


def recipe_repo(tmp_path: pathlib.Path, old: str = OLD_RECIPE) -> tuple[pathlib.Path, pathlib.Path, str]:
    root = repo(tmp_path)
    recipe = root / "packages/demo/package.yaml"
    recipe.write_text(old)
    return root, recipe, commit(root)


@pytest.mark.parametrize("new", [
    pytest.param(OLD_RECIPE.replace("[debian]", "[el10, debian]"), id="target-only"),
    pytest.param(EL10_ADDED, id="target-and-build-dependencies"),
    pytest.param(
        EL10_ADDED.replace("targets: [el10", "  runtime: {targets: {el10: [foo]}}\ntargets: [el10"),
        id="first-runtime-dependencies",
    ),
    pytest.param(EL10_ADDED + "ci: {peers: {el10: [dep]}}\n", id="target-and-its-peers"),
])
def test_pure_target_addition_selects_only_the_added_target(tmp_path, new):
    root, recipe, base = recipe_repo(tmp_path)
    recipe.write_text(new)
    assert planned(root, base, "packages/demo/package.yaml") == {"el10"}


def test_target_added_with_its_catalog_mapping_selects_only_that_target(tmp_path):
    root = repo(tmp_path)
    catalog = root / CATALOG
    mapped = catalog.read_text()
    catalog.write_text(mapped.replace("cmake: {el10: [cmake], ", "cmake: {"))
    recipe = root / "packages/demo/package.yaml"
    recipe.write_text(OLD_RECIPE)
    base = commit(root)
    catalog.write_text(mapped)
    recipe.write_text(EL10_ADDED)
    assert planned(root, base, CATALOG, "packages/demo/package.yaml") == {"el10"}


def test_target_addition_with_a_format_script_still_builds_that_format(tmp_path):
    root, recipe, base = recipe_repo(tmp_path)
    recipe.write_text(EL10_ADDED)
    assert planned(
        root, base, "packages/demo/package.yaml", "scripts/assemble-deb-source-tree.py"
    ) == {"el10", "debian"}


@pytest.mark.parametrize("new", [
    pytest.param(EL10_ADDED + "version: 2\n", id="another-field"),
    pytest.param(EL10_ADDED.replace("[libfoo-dev]", "[libfoo-dev, libbar-dev]"), id="existing-target-dependency"),
    pytest.param(EL10_ADDED.replace("[cmake]", "[cmake, rust]"), id="shared-capability"),
    pytest.param(EL10_ADDED + "verify: {targets: {el10: {smoke: 'true'}}}\n", id="other-per-target-key"),
    pytest.param(OLD_RECIPE + "# comment\n", id="no-target-added"),
    pytest.param(EL10_ADDED + "ci: {peers: [dep]}\n", id="peers-for-every-target"),
    pytest.param(EL10_ADDED + "ci: {peers: {debian: [dep]}}\n", id="existing-target-peers"),
    pytest.param(EL10_ADDED + "ci: {alma_candidate: true, peers: {el10: [dep]}}\n", id="other-ci-key"),
])
def test_mixed_recipe_change_selects_every_declared_target(tmp_path, new):
    root, recipe, base = recipe_repo(tmp_path, OLD_RECIPE)
    recipe.write_text(new)
    assert planned(root, base, "packages/demo/package.yaml") == set(planner.load_yaml(recipe)["targets"])


def test_target_replacement_selects_every_declared_target(tmp_path):
    root, recipe, base = recipe_repo(tmp_path, OLD_RECIPE.replace("[debian]", "[debian, el10]"))
    factory = root / CATALOG
    factory.write_text(factory.read_text().replace(
        "dependency_catalog:",
        "  arch: {format: pkg.tar.zst, architectures: [x86_64], probe_image: example/arch@sha256:abc}\n"
        "dependency_catalog:",
    ))
    recipe.write_text(OLD_RECIPE.replace("[debian]", "[debian, arch]"))
    assert planned(root, base, "packages/demo/package.yaml") == {"debian", "arch"}


def test_target_addition_with_another_recipe_file_selects_every_target(tmp_path):
    root, recipe, base = recipe_repo(tmp_path)
    recipe.write_text(EL10_ADDED)
    assert planned(root, base, "packages/demo/package.yaml", "packages/demo/fix.patch") == {"el10", "debian"}


def test_new_recipe_selects_every_declared_target(tmp_path):
    root = repo(tmp_path)
    recipe = root / "packages/demo/package.yaml"
    recipe.unlink()
    base = commit(root)
    recipe.write_text(EL10_ADDED)
    assert planned(root, base, "packages/demo/package.yaml") == {"el10", "debian"}


@pytest.mark.parametrize("old", ["targets: [debian\n", "", "- not a mapping\n"])
def test_unparsable_base_recipe_selects_every_declared_target(tmp_path, old):
    root, recipe, base = recipe_repo(tmp_path, old)
    recipe.write_text(EL10_ADDED)
    assert planned(root, base, "packages/demo/package.yaml") == {"el10", "debian"}


def test_unknown_base_revision_selects_every_declared_target(tmp_path):
    root, recipe, _ = recipe_repo(tmp_path)
    recipe.write_text(EL10_ADDED)
    assert planned(root, "0" * 39 + "1", "packages/demo/package.yaml") == {"el10", "debian"}
