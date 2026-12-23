"""An Alma cell installs against the siblings it needs, from a signed local repo.

Alma has no published index, so `iio-niri` built and then failed its install
check with `nothing provides niri` (tunaos-packages#1499). A recipe that sets
`ci.alma_candidate` gets its runtime providers built in the same run, signed
with a key that lives only for that run.
"""
from __future__ import annotations

import configparser
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
VERIFIER = ROOT / "scripts/verify-package-factory-cell.sh"
WRAPPER = ROOT / "scripts/build-alma-cell-candidate.sh"
IIO_NIRI = "packages/iio-niri/package.yaml"
FACTORY = yaml.safe_load((ROOT / "manifests/package-factory.yaml").read_text(encoding="utf-8"))
ALMA_CELLS = [(target, arch) for target in ("alma10", "alma10-kitten") for arch in ("x86_64", "aarch64")]


def _image(target: str, arch: str) -> str:
    return FACTORY["targets"][target]["probe_images"][arch]


def _module():
    spec = importlib.util.spec_from_file_location(
        "alma_cell_candidate", ROOT / "scripts/alma-cell-candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- the plan ---------------------------------------------------------------


@pytest.mark.parametrize("target,arch", ALMA_CELLS)
def test_iio_niri_plan_builds_niri_and_its_factory_dependencies(target, arch):
    document = _module().plan_cell(ROOT, IIO_NIRI, target, arch, _image(target, arch), "a" * 40)
    assert document["requestedRoots"] == ["niri"]
    names = [name for wave in document["waves"] for name in wave]
    assert names.index("libseat") < names.index("niri")
    # The cell's own package is under test. It must not come from this repo.
    assert "iio-niri" not in names
    assert document["readiness"] is False


def test_the_chain_accepts_the_run_local_identity(tmp_path):
    """The existing chain executor compares every identity field first."""
    module = _module()
    document = module.plan_cell(
        ROOT, IIO_NIRI, "alma10", "x86_64", _image("alma10", "x86_64"), "a" * 40)
    meta, state = tmp_path / "meta", tmp_path / "state"
    meta.mkdir()
    state.mkdir()
    (meta / "identity.json").write_text(json.dumps(module.run_identity(document)), encoding="utf-8")
    (state / "identity.json").write_text("{}", encoding="utf-8")
    result = module.chain.execute(
        document, root=ROOT, repo=tmp_path / "repo", state=state, meta=meta,
        work=tmp_path / "work", builder=None, verifier=None, budget_seconds=1, elapsed_seconds=2)
    assert result["chainComplete"] is False
    assert {"niri", "libseat"} <= set(result["pendingPackages"])


def test_a_recipe_that_does_not_ask_gets_no_plan():
    assert _module().plan_cell(
        ROOT, "packages/evtest/package.yaml", "alma10", "x86_64",
        _image("alma10", "x86_64"), "a" * 40) is None


def test_the_candidate_must_use_the_image_the_cell_verifies_in():
    with pytest.raises(ValueError, match="image"):
        _module().plan_cell(ROOT, IIO_NIRI, "alma10", "x86_64",
                            _image("alma10", "aarch64"), "a" * 40)


@pytest.mark.parametrize("ci,targets", [
    ({"alma_candidate": "yes"}, ["alma10"]),
    ({"alma_candidate": True}, ["el10"]),
])
def test_a_malformed_or_unused_key_is_rejected(ci, targets):
    from tideforge_compiler import validate_common

    recipe = yaml.safe_load((ROOT / IIO_NIRI).read_text(encoding="utf-8"))
    recipe.update(ci=ci, targets=targets)
    with pytest.raises(SystemExit):
        validate_common(recipe)


# --- the signing key --------------------------------------------------------


def _wrapper(tmp_path: Path, complete: bool) -> tuple[subprocess.CompletedProcess, Path]:
    """Run the wrapper with the chain tools replaced by recorders."""
    project, stubs = tmp_path / "project", tmp_path / "bin"
    (project / "scripts").mkdir(parents=True)
    stubs.mkdir()
    shutil.copy(WRAPPER, project / "scripts")
    (project / "scripts/alma-cell-candidate.py").write_text(
        "import pathlib,sys\n"
        "out=pathlib.Path(sys.argv[sys.argv.index('--output')+1])\n"
        "(out/'meta').mkdir(parents=True)\n(out/'plan.json').write_text('{}')\n", encoding="utf-8")
    (project / "scripts/candidate-rpm-repository.py").write_text(
        "import pathlib,sys\n"
        "state=pathlib.Path(sys.argv[sys.argv.index('--state')+1])\n"
        "repo=pathlib.Path(sys.argv[sys.argv.index('--repo')+1])\n"
        "(state/'gnupg').mkdir(parents=True,exist_ok=True)\n"
        "(state/'gnupg/secret').touch()\nrepo.mkdir(parents=True,exist_ok=True)\n", encoding="utf-8")
    (project / "scripts/run-alma-recipe-chain.py").write_text(
        "import json,pathlib,sys\n"
        "pathlib.Path(sys.argv[sys.argv.index('--output')+1])"
        f".write_text(json.dumps({{'chainComplete': {complete}}}))\n", encoding="utf-8")
    for name in ("sudo", "createrepo_c", "rpmsign", "gpgconf"):
        (stubs / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (stubs / name).chmod(0o755)
    private = tmp_path / "runner"
    private.mkdir()
    result = subprocess.run(
        ["bash", "scripts/build-alma-cell-candidate.sh", IIO_NIRI, str(tmp_path / "out")],
        cwd=project, capture_output=True, text=True, check=False,
        env={**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "RUNNER_TEMP": str(private),
             "TARGET": "alma10", "ARCHITECTURE": "x86_64", "IMAGE": "image"})
    return result, private


@pytest.mark.parametrize("complete", [True, False])
def test_the_private_key_is_outside_the_cell_and_removed_on_exit(tmp_path, complete):
    result, private = _wrapper(tmp_path, complete)
    # A chain that stopped early has not supplied every dependency.
    assert (result.returncode == 0) is complete, result.stderr
    assert list(private.iterdir()) == []
    assert not list((tmp_path / "out").rglob("secret"))
    if complete:
        assert result.stdout.splitlines()[-1] == str(tmp_path / "out/repo")


def test_the_candidate_is_never_cached_or_shipped():
    text = (ROOT / ".github/workflows/package-factory-cell.yml").read_text(encoding="utf-8")
    # Cell paths are written `.factory/${{ matrix.id }}/<name>`.
    assert "matrix.id }}/artifacts" in text
    assert "matrix.id }}/alma-candidate" not in text
    assert '"$out/alma-candidate"' in VERIFIER.read_text(encoding="utf-8")


# --- the install check ------------------------------------------------------


def _verify(tmp_path: Path, candidate: bool) -> list[list[str]]:
    """Run the verifier with a stub docker; return each docker argv."""
    project, stubs, out = tmp_path / "project", tmp_path / "bin", tmp_path / "out"
    for path in (project, stubs, out / "artifacts"):
        path.mkdir(parents=True)
    shutil.copytree(ROOT / "scripts", project / "scripts")
    for name in ("manifests", "packages", "public.gpg"):
        (project / name).symlink_to(ROOT / name)
    repo = tmp_path / "candidate"
    repo.mkdir()
    (project / "scripts/build-alma-cell-candidate.sh").write_text(
        f"echo '{repo if candidate else ''}'\n", encoding="utf-8")
    calls = tmp_path / "calls"
    (stubs / "docker").write_text(
        f'#!/bin/bash\nprintf "%s\\0" "$@" >> "{calls}"\nprintf "\\1\\0" >> "{calls}"\n', encoding="utf-8")
    (stubs / "docker").chmod(0o755)
    subprocess.run(
        ["bash", "scripts/verify-package-factory-cell.sh"], cwd=project, check=True, capture_output=True,
        env={**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "OUT_DIR": str(out),
             "CELL_ID": "cell", "ENGINE": "tideforge", "FORMAT": "rpm", "RECIPE": IIO_NIRI,
             "TARGET": "alma10", "ARCHITECTURE": "x86_64", "IMAGE": _image("alma10", "x86_64")})
    return [call.split("\0")[:-1] for call in calls.read_text(encoding="utf-8").split("\1\0")[:-1]]


def _install(tmp_path: Path, argv: list[str]) -> tuple[configparser.ConfigParser, list[str]]:
    """Run the install container's script with a recording dnf."""
    stubs, artifacts = tmp_path / "container-bin", tmp_path / "rpms"
    repos, candidate = tmp_path / "yum.repos.d", tmp_path / "mounted"
    for path in (stubs, artifacts, repos, candidate / "repodata"):
        path.mkdir(parents=True)
    (artifacts / "iio-niri.rpm").touch()
    (candidate / "candidate-public.gpg").write_text("key", encoding="utf-8")
    (candidate / "repodata/repomd.xml.asc").write_text("signature", encoding="utf-8")
    log = tmp_path / "commands"
    for name in ("dnf", "rpm", "createrepo_c"):
        (stubs / name).write_text(f'#!/bin/bash\necho "{name} $*" >> "{log}"\n', encoding="utf-8")
        (stubs / name).chmod(0o755)
    (tmp_path / "smoke.sh").write_text(f'echo smoke >> "{log}"\n', encoding="utf-8")
    body = argv[-1]
    # /candidate-repo stays literal inside the repo file; only the tests on the
    # mounted files move.
    for path, local in {
        "test -s /candidate-repo/": f"test -s {candidate}/", "/factory-repo": tmp_path / "factory-repo",
        "/artifacts/": f"{artifacts}/", "/etc/yum.repos.d": repos, "/smoke.sh": tmp_path / "smoke.sh",
    }.items():
        body = body.replace(path, str(local))
    env = dict(value.split("=", 1) for flag, value in zip(argv, argv[1:], strict=False) if flag == "--env")
    subprocess.run(["bash", "-c", body], check=True, capture_output=True,
                   env={"PATH": f"{stubs}:/usr/bin:/bin", **env})
    parser = configparser.ConfigParser(interpolation=None)
    for path in repos.iterdir():
        parser.read(path)
    return parser, log.read_text(encoding="utf-8").splitlines()


def test_alma_install_check_resolves_siblings_from_the_signed_candidate(tmp_path):
    _lint, install = _verify(tmp_path, candidate=True)
    assert f"{tmp_path / 'candidate'}:/candidate-repo:ro" in install
    assert "PUBLISHED_INDEX=" in install
    repos, commands = _install(tmp_path, install)
    candidate = repos["tunaos-candidate"]
    assert candidate["baseurl"] == "file:///candidate-repo"
    assert candidate["gpgkey"] == "file:///candidate-repo/candidate-public.gpg"
    assert candidate["gpgcheck"] == candidate["repo_gpgcheck"] == "1"
    # Only the cell's own fresh output is unsigned, and it outranks the rest.
    assert repos["tideforge"]["gpgcheck"] == "0"
    assert int(repos["tideforge"]["priority"]) < int(candidate["priority"]) < 99
    # --nogpgcheck would switch the check off for the candidate as well.
    assert "dnf -y install iio-niri" in commands
    assert not any("--nogpgcheck" in command for command in commands)
    assert commands[-2:] == ["rpm -q iio-niri", "smoke"]


def test_a_cell_without_a_candidate_installs_as_before(tmp_path):
    _lint, install = _verify(tmp_path, candidate=False)
    assert not any("/candidate-repo:ro" in argument for argument in install)
    repos, commands = _install(tmp_path, install)
    assert repos.sections() == []
    [command] = [c for c in commands if c.endswith(" iio-niri") and c.startswith("dnf")]
    assert "--repofrompath tideforge,file:" in command
    assert commands[-1] == "smoke"
