"""Arch packages must be able to reach a consumer.

Arch was the last format with no publisher at all (#479). 23 recipes target it
-- the DankMaterialShell stack, niri, greetd, bazaar, libseat -- and every one
was planned, built, verified, smoke-tested and then unreachable, with
docs/FACTORY-STATUS.md reporting "no published_index declared".

The two hazards this publisher must not repeat, both learned the hard way in
scripts/arch-clean-install.sh:

  db naming     repo-add writes <name>.db.tar.gz, but pacman requests
                <name>.db. On a filesystem that is a symlink repo-add makes;
                over HTTP from an object store there are no symlinks, so the
                db must exist under the requested name as a real object.

  repo ordering pacman resolves `-S <name>` by walking sync repositories in
                CONFIGURATION ORDER and taking the first that provides the
                name -- it does not compare versions. With our repository
                listed after [core]/[extra], every package that also exists in
                official Arch would be installed FROM Arch. Run 31113235209
                built bazaar 0.9.1-1 and reported 0.9.2-1 from `pacman -Q`;
                niri, greetd and dgop all exist upstream too.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-arch-publish.py"
WORKFLOW = ROOT / ".github" / "workflows" / "publish-tideforge-arch.yml"
WAVE = ROOT / "scripts" / "publish-arch-wave.sh"
VERIFY = ROOT / "scripts" / "arch-verify-published.sh"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PLANNER), *args], cwd=ROOT, capture_output=True, text=True)


def planned(*args: str) -> dict:
    result = run(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_publisher_exists():
    assert WORKFLOW.is_file()


def test_it_is_dispatch_only():
    """Publishing is a deliberate act, not a side effect of a merge — the same
    posture as the rpm and deb publishers."""
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = spec[True] if True in spec else spec["on"]
    assert list(triggers) == ["workflow_dispatch"]


def test_it_shares_the_publish_concurrency_group():
    """All publishers rclone sync into the same bucket, and sync makes the
    destination match the source, so two at once can delete each other's
    packages (#124)."""
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert spec["concurrency"]["group"] == "publish-rpms"
    assert spec["concurrency"]["cancel-in-progress"] is False


def test_it_publishes_to_the_contract_r2_path():
    factory = yaml.safe_load((ROOT / "manifests" / "package-factory.yaml").read_text(encoding="utf-8"))
    r2 = factory["targets"]["arch"]["r2_path"]
    for row in planned("--packages", "greetd")["publish"]["include"]:
        assert row["src"] == r2.replace("{arch}", row["arch"])


def test_the_db_is_written_under_the_name_pacman_requests():
    """repo-add produces <name>.db.tar.gz; pacman asks for <name>.db. Over
    HTTP there is no symlink to bridge them."""
    text = WAVE.read_text(encoding="utf-8")
    assert 'cp -f --remove-destination "$repo/$name.db.tar.gz" "$repo/$name.db"' in text


def test_our_repository_is_configured_before_core_and_extra():
    """The ordering hazard. If [core] appeared first, a package that also
    exists upstream would be installed from Arch and the verify would assert
    nothing about what we published."""
    text = VERIFY.read_text(encoding="utf-8")
    # Execute only the config renderer, with already validated native repo
    # identities. No package/key/network command executes in this fixture.
    block = text.split("\n{\n", 1)[1].split("\n} > /tmp/tunaos-pacman.conf", 1)[0]
    emitted = subprocess.check_output(
        ["bash", "-c", "{\n" + block + "\n}"], text=True,
        env=dict(os.environ, REPO_NAME="tunaos", URL="https://repo.tunaos.org/pacman/arch/aarch64/",
                 native_repositories="core\nextra\nalarm\naur"),
    )
    sections = [line[1:-1] for line in emitted.splitlines() if line.startswith("[") and line.endswith("]")]
    assert sections == ["options", "tunaos", "core", "extra", "alarm", "aur"]
    assert sections.index("tunaos") < sections.index("core") < sections.index("extra")


def test_the_verify_asserts_each_package_came_from_our_repository():
    """Ordering alone is a precaution; this is the assertion that would have
    caught run 31113235209."""
    text = VERIFY.read_text(encoding="utf-8")
    assert "resolves to repository" in text
    assert 'if [ "$origin" != "$REPO_NAME" ]' in text


def test_the_wave_refuses_to_publish_nothing():
    """An empty wave would rclone sync an empty tree over the live repository."""
    assert "refusing to publish an empty wave" in WAVE.read_text(encoding="utf-8")


def test_the_wave_refuses_to_let_the_repository_shrink():
    assert "refusing to sync" in WAVE.read_text(encoding="utf-8")


def test_a_package_that_does_not_target_arch_is_refused():
    result = run("--packages", "evtest")
    assert result.returncode != 0
    assert "does not target arch" in result.stderr


def test_the_pull_down_drops_the_db_it_regenerates():
    """The db is rebuilt from the full package set; round-tripping a stale one
    risks publishing an index that disagrees with the payloads beside it."""
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    pull = next(step for step in spec["jobs"]["publish"]["steps"]
                if step.get("name") == "Pull the existing repository from GHCR")
    assert "rm -f repo/*.db* repo/*.files*" in pull["run"]


def test_the_curated_default_wave_is_an_explicit_list():
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = spec[True] if True in spec else spec["on"]
    default = triggers["workflow_dispatch"]["inputs"]["packages"]["default"]
    assert default and "," in default
    for name in default.split(","):
        assert (ROOT / "packages" / name.strip() / "package.yaml").is_file(), name


def steps_invoking(script: str) -> list[dict]:
    """Every step in the workflow whose run block mentions `script`."""
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return [
        step
        for job in spec["jobs"].values()
        for step in job.get("steps", [])
        if script in (step.get("run") or "")
    ]


def test_indexing_happens_inside_the_arch_container():
    """repo-add ships in Arch's `pacman` package and does NOT exist on
    ubuntu-latest. A host-side invocation fails on the first dispatch — which
    is exactly what the first draft of this workflow did, installing only
    libarchive-tools/zstd/gpg and then calling repo-add.

    Asserted per-step rather than by scanning a window of the file: a window
    wide enough to hold the step also holds its neighbours, so a host-side
    invocation sitting next to any other `docker run` reads as containerised.
    """
    invocations = steps_invoking("publish-arch-wave.sh")
    assert invocations, "nothing runs the wave script"
    for step in invocations:
        run = step["run"]
        where = step.get("name", "<unnamed>")
        assert "docker run" in run, f"{where}: wave script must run in the Arch container"
        assert '"${MATRIX_IMAGE}"' in run and step["env"]["MATRIX_IMAGE"] == "${{ matrix.image }}", (
            f"{where}: must use the exact planned native Arch image")
        assert "needs.plan.outputs.image" not in run, f"{where}: cannot use one image for both architectures"
        assert "--env TUNAOS_ARCHITECTURE" in run, f"{where}: must bind the requested native architecture"
        # The container path proves the mount, and a host-relative path would
        # not resolve inside the image.
        assert "/scripts/publish-arch-wave.sh" in run, f"{where}: must use the mounted path"
        assert "bash scripts/publish-arch-wave.sh" not in run, f"{where}: host-side invocation"
        assert run.index("docker run") < run.index("publish-arch-wave.sh"), (
            f"{where}: the script is invoked before any container is started"
        )


def test_no_host_step_reaches_for_pacman_tooling():
    """The counterpart guard: repo-add/repo-remove must not appear in a step
    that has not entered the container."""
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for job in spec["jobs"].values():
        for step in job.get("steps", []):
            run = step.get("run") or ""
            if "repo-add" in run:
                assert "docker run" in run, step.get("name", "<unnamed>")


def test_the_wave_script_refuses_to_run_without_repo_add():
    """Belt and braces: if someone moves the step back onto the host, the
    script says why rather than dying on 'repo-add: command not found'."""
    text = WAVE.read_text(encoding="utf-8")
    assert "command -v repo-add" in text
    assert "must run inside an Arch container" in text


def test_the_host_does_not_pretend_to_install_repo_add():
    """apt has no package providing repo-add; installing libarchive-tools and
    zstd looks like it addresses this and does not."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "apt-get install" not in text


def test_the_signing_key_is_imported_where_it_is_used():
    """Mounting the runner's ~/.gnupg into the container brings permission and
    uid-mapping problems; importing inside avoids both."""
    text = WAVE.read_text(encoding="utf-8")
    assert "GPG_PRIVATE_KEY" in text and "gpg --batch --import" in text
    assert "$HOME/.gnupg" not in WORKFLOW.read_text(encoding="utf-8")


def test_served_install_requires_the_committed_signing_key():
    text = VERIFY.read_text(encoding="utf-8")
    assert "SigLevel = Optional TrustAll" not in text
    assert "SigLevel = Required DatabaseOptional" in text
    assert 'pacman-key --add "$PUBLIC_KEY"' in text
    assert "4E5CC9F8B3B521793D95266E629BE6EA45188366" in text
    workflow = (ROOT / ".github/workflows/publish-tideforge-arch.yml").read_text(encoding="utf-8")
    assert '--volume "$PWD/public.gpg:/keys/tunaos-public.gpg:ro"' in workflow


@pytest.fixture
def admission_planner(tmp_path, monkeypatch):
    specification = importlib.util.spec_from_file_location("arch_admission_publish", PLANNER)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    monkeypatch.setattr(module.publisher_contract, "ROOT", tmp_path)
    for name, admission in (("gdm", {"arch": ["x86_64"]}), ("demo", None), ("greetd", None)):
        path = tmp_path / "packages" / name / "package.yaml"
        path.parent.mkdir(parents=True)
        data = {"name": name, "targets": ["arch"]}
        if admission is not None:
            data["architectures"] = admission
        path.write_text(yaml.safe_dump(data))
    return module


def test_recipe_without_admission_keeps_all_publisher_architectures(admission_planner):
    result = admission_planner.plan(["demo"], None)
    assert result["arches"] == ["x86_64", "aarch64"]
    assert [row["arch"] for row in result["build"]["include"]] == result["arches"]
    assert [row["arch"] for row in result["publish"]["include"]] == result["arches"]
    assert [row["packages"] for row in result["publish"]["include"]] == ["demo", "demo"]


def test_gdm_defaults_to_only_its_admitted_architecture(admission_planner):
    result = admission_planner.plan(["gdm"], None)
    assert result["arches"] == ["x86_64"]
    assert [(row["package"], row["arch"]) for row in result["build"]["include"]] == [
        ("gdm", "x86_64"),
    ]
    assert [row["arch"] for row in result["publish"]["include"]] == ["x86_64"]
    assert result["image"] == result["build"]["include"][0]["image"]
    assert result["publish"]["include"][0]["packages"] == "gdm"


@pytest.mark.parametrize("arches", [["aarch64"], ["x86_64", "aarch64"]])
def test_explicit_unsupported_gdm_publication_is_rejected(admission_planner, arches):
    with pytest.raises(SystemExit, match="gdm does not support.*aarch64"):
        admission_planner.plan(["demo", "gdm"], arches)


def test_mixed_default_wave_builds_per_recipe_and_publishes_only_built_arches(admission_planner):
    result = admission_planner.plan(["gdm", "demo"], None)
    assert [(row["package"], row["arch"]) for row in result["build"]["include"]] == [
        ("gdm", "x86_64"), ("demo", "x86_64"), ("demo", "aarch64"),
    ]
    assert result["arches"] == ["x86_64", "aarch64"]
    assert [row["arch"] for row in result["publish"]["include"]] == result["arches"]
    assert [row["packages"] for row in result["publish"]["include"]] == ["gdm,demo", "demo"]
    assert result["image"] == ""


def test_explicit_supported_gdm_publication_is_admitted(admission_planner):
    result = admission_planner.plan(["gdm", "demo"], ["x86_64"])
    assert [row["arch"] for row in result["build"]["include"]] == ["x86_64", "x86_64"]
    assert result["arches"] == ["x86_64"]
    assert result["publish"]["include"][0]["packages"] == "gdm,demo"


@pytest.mark.parametrize("admission,message", [
    ({"unknown": ["x86_64"]}, "not in recipe targets"),
    ({"arch": []}, "non-empty list"),
    ({"arch": ["x86_64", "x86_64"]}, "must be unique"),
    ({"arch": ["riscv64"]}, "unsupported"),
])
def test_invalid_recipe_admission_cannot_enter_a_publish_wave(
    admission_planner, admission, message,
):
    path = admission_planner.publisher_contract.ROOT / "packages/gdm/package.yaml"
    path.write_text(yaml.safe_dump({
        "name": "gdm", "targets": ["arch"], "architectures": admission,
    }))
    with pytest.raises(SystemExit, match=message):
        admission_planner.plan(["gdm"], None)


@pytest.mark.parametrize("packages,expected", [
    (["gdm", "greetd"], {"x86_64": "gdm,greetd", "aarch64": "greetd"}),
    (["greetd", "gdm"], {"x86_64": "greetd,gdm", "aarch64": "greetd"}),
])
def test_served_verification_package_lists_match_actual_builds(
    admission_planner, packages, expected,
):
    result = admission_planner.plan(packages, None)
    assert {row["arch"]: row["packages"] for row in result["publish"]["include"]} == expected
    for row in result["publish"]["include"]:
        assert row["packages"].split(",") == [
            build["package"] for build in result["build"]["include"]
            if build["arch"] == row["arch"]
        ]


def test_served_verification_uses_the_architecture_specific_planned_packages():
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert jobs["verify"]["strategy"]["matrix"] == jobs["publish"]["strategy"]["matrix"]
    steps = [
        step for step in jobs["verify"]["steps"]
        if "arch-verify-published.sh" in step.get("run", "")
    ]
    assert steps
    for step in steps:
        assert step["env"]["PACKAGES"] == "${{ matrix.packages }}"
        assert "--env PACKAGES" in step["run"]
        assert "inputs.packages" not in step["run"]


VERIFY_STUBS = {
    "gpg": "echo fpr:::::::::4E5CC9F8B3B521793D95266E629BE6EA45188366:",
    "pacman-key": "exit 0",
    # arch-native-policy.sh is run through `bash`; answer for it and nothing else.
    "bash": '[ "$2" != repositories ] || printf "core\\nextra\\n"',
    "pacman": """printf '%s\\n' "$*" >> "$PACMAN_LOG"
case "$*" in *-Si*) echo 'Repository      : tunaos' ;; esac""",
}


def test_served_verification_never_does_a_partial_upgrade(tmp_path):
    """Run 50907228324: the aarch64 image carried openssl 3.6.5, which owns
    libcrypto.so.3. `-Sy` then `-S tuna-desktop` pulled python's new openssl-3
    dependency, which owns the same file, and left the image's openssl behind.
    Every sync must upgrade, in the same transaction that installs the wave."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in VERIFY_STUBS.items():
        stub = stubs / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    log = tmp_path / "pacman.log"
    result = subprocess.run(
        ["/bin/bash", str(VERIFY)], capture_output=True, text=True, timeout=30,
        env=dict(
            os.environ, PATH=f"{stubs}:{os.environ['PATH']}", PACMAN_LOG=str(log),
            URL="http://127.0.0.1/pacman/arch/aarch64/", REPO_NAME="tunaos",
            PACKAGES="tuna-desktop,greetd",
        ),
    )
    assert result.returncode == 0, result.stderr
    transactions = [
        line.split() for line in log.read_text().splitlines()
        if "-Q" not in line and "-Si" not in line
    ]
    assert len(transactions) == 1, transactions
    assert "-Syu" in transactions[0]
    assert transactions[0][-2:] == ["tuna-desktop", "greetd"]
