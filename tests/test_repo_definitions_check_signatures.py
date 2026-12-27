"""No repo definition here may read repo.tunaos.org with signature checks off.

Every publisher signs its packages and its index, and a build root that skips
the check installs whatever the registry serves, runs it, and has the output
signed with the release key (#1008). Earlier instances (#394, #509) were each
true when written and went stale unnoticed, because nothing compared them.

`file://` repositories are exempt: they hold this run's own output, or a tree
whose digest was verified before it was mounted.
"""
from __future__ import annotations

import collections
import configparser
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
HOST = "https://repo.tunaos.org/"
EXCEPTIONS = yaml.safe_load(
    (ROOT / "tests" / "repo_gpgcheck_exceptions.yaml").read_text(encoding="utf-8"))
MOCK_CONFIGS = sorted((ROOT / "mock").glob("*.cfg"))
CONTRIB = sorted(p for p in (ROOT / "contrib").rglob("*") if p.is_file())
SCRIPTS = sorted(p for p in (ROOT / "scripts").rglob("*")
                 if p.suffix in {".sh", ".py"} and p.is_file())
TEST_YAML = sorted((ROOT / "tests").glob("*.yaml"))
RUNNER = ROOT / "scripts" / "run-package-factory-cell.sh"
VERIFIER = ROOT / "scripts" / "verify-package-factory-cell.sh"
MOCK_KEY = "/etc/pki/mock/RPM-GPG-KEY-tunaos"


# --- readers ----------------------------------------------------------------


def parse_ini(text: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.read_string(text)
    return parser


def mock_repos(path: Path) -> configparser.ConfigParser:
    """The dnf.conf mock ends up with, so a stanza that a family config
    derives with .replace() is checked in its final form."""
    # The distro templates live in mock-core-configs; hummingbird-ci.cfg only
    # requires that these two sections exist.
    options: dict = {
        "dnf.conf": "[main]\n[fedora]\n[updates]\n",
        "yum.conf": "",  # mock's alias of dnf.conf
        "plugin_conf": collections.defaultdict(
            dict, bind_mount_opts={"dirs": []}),
        "macros": {},
    }

    def include(name: str) -> None:
        if not Path(name).is_absolute():
            run(ROOT / "mock" / name)

    def run(source: Path) -> None:
        exec(compile(source.read_text(encoding="utf-8"), str(source), "exec"),
             {"config_opts": options, "include": include})

    run(path)
    return parse_ini(options["dnf.conf"] + options["yum.conf"])


def contrib_repos(text: str) -> configparser.ConfigParser:
    """Stanzas of a .repo file, or of the heredoc an installer writes."""
    variables = {
        name: default or value for name, default, value in re.findall(
            r'^(\w+)="(?:\$\{\w+:-([^}"]*)\}|([^"$]*))"$', text, re.M)}
    text = re.sub(r"(?<!\\)\$\{(\w+)\}",
                  lambda m: variables.get(m.group(1), m.group(0)), text)
    stanzas = re.findall(r"^\[[\w.$-]+\]\n(?:[#\w].*\n)+", text, re.M)
    return parse_ini("\n".join(
        re.sub(r"^EOF$", "", stanza, flags=re.M) for stanza in stanzas
    ).replace("\\$", "$"))


def yaml_repos(text: str) -> list[configparser.ConfigParser]:
    """Stanzas in each string of a YAML document, such as a VM's provision
    script. Loading the YAML removes the indentation of a block scalar."""
    def strings(node):
        if isinstance(node, str):
            yield node
        elif isinstance(node, (dict, list)):
            for child in node.values() if isinstance(node, dict) else node:
                yield from strings(child)

    return [contrib_repos(string) for string in strings(yaml.safe_load(text))]


def script_lines(text: str) -> list[str]:
    """Commands with `\\` continuations joined, comments dropped."""
    return [line.strip() for line in re.sub(r"\\\n\s*", " ", text).splitlines()
            if not line.strip().startswith("#")]


# --- rules ------------------------------------------------------------------


def stanza_problems(repo, exceptions=EXCEPTIONS) -> list[str]:
    baseurl = repo.get("baseurl", "")
    if not baseurl.startswith(HOST):
        return []
    problems = []
    if repo.get("gpgcheck") != "1":
        problems.append("gpgcheck is not 1")
    if not repo.get("gpgkey"):
        problems.append("no gpgkey")
    prefix = baseurl.removeprefix(HOST).strip("/")
    if repo.get("repo_gpgcheck") != "1" and prefix not in exceptions:
        problems.append(f"repo_gpgcheck is not 1 and {prefix} is not in "
                        "tests/repo_gpgcheck_exceptions.yaml")
    return problems


def script_problems(text: str) -> list[str]:
    lines = script_lines(text)
    problems = []
    for number, line in enumerate(lines):
        if re.search(r"\bdeb \[", line) and not re.search(r"\] file:", line):
            if "trusted=yes" in line or "signed-by=" not in line:
                problems.append(f"apt source without a pinned key: {line}")
        if re.search(r"\bzypper\b.*\baddrepo\b", line) and "file://" not in line:
            if "--gpgcheck-strict" not in line:
                problems.append(f"zypper repo without --gpgcheck-strict: {line}")
            if not any("rpm --import" in earlier for earlier in lines[:number]):
                problems.append(f"no key imported before: {line}")
    return problems


# --- the gate ---------------------------------------------------------------


@pytest.mark.parametrize("path", MOCK_CONFIGS, ids=lambda p: p.name)
def test_mock_stanzas_check_signatures(path):
    repos = mock_repos(path)
    if HOST in path.read_text(encoding="utf-8"):
        assert any(repos[s].get("baseurl", "").startswith(HOST) for s in repos.sections())
    assert {s: p for s in repos.sections() if (p := stanza_problems(repos[s]))} == {}


@pytest.mark.parametrize("path", CONTRIB, ids=lambda p: p.name)
def test_contrib_stanzas_check_signatures(path):
    repos = contrib_repos(path.read_text(encoding="utf-8"))
    assert any(repos[s].get("baseurl", "").startswith(HOST) for s in repos.sections()), (
        f"{path.name}: found no stanza on {HOST}; the reader no longer matches the file")
    assert {s: p for s in repos.sections() if (p := stanza_problems(repos[s]))} == {}


@pytest.mark.parametrize("path", TEST_YAML, ids=lambda p: p.name)
def test_yaml_embedded_stanzas_check_signatures(path):
    text = path.read_text(encoding="utf-8")
    stanzas = [repos[s] for repos in yaml_repos(text) for s in repos.sections()]
    named = re.findall(rf"^[^#\n]*baseurl *= *({re.escape(HOST)}.*)$", text, re.M)
    read = [s["baseurl"] for s in stanzas if s.get("baseurl", "").startswith(HOST)]
    assert sorted(read) == sorted(named), (
        f"{path.name}: the reader misses a stanza on {HOST}")
    assert {s.name: p for s in stanzas if (p := stanza_problems(s))} == {}


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_script_repo_lines_check_signatures(path):
    assert script_problems(path.read_text(encoding="utf-8")) == []


def test_every_exception_is_needed_and_has_a_reason():
    unchecked = set()
    sources = [mock_repos(p) for p in MOCK_CONFIGS]
    sources += [contrib_repos(p.read_text(encoding="utf-8")) for p in CONTRIB]
    sources += [r for p in TEST_YAML for r in yaml_repos(p.read_text(encoding="utf-8"))]
    for repos in sources:
        for section in repos.sections():
            baseurl = repos[section].get("baseurl", "")
            if baseurl.startswith(HOST) and repos[section].get("repo_gpgcheck") != "1":
                unchecked.add(baseurl.removeprefix(HOST).strip("/"))
    assert set(EXCEPTIONS) == unchecked
    assert all(isinstance(r, str) and r.strip() for r in EXCEPTIONS.values())


# --- the key reaches the package manager ------------------------------------


def test_mock_configs_name_the_key_every_mock_path_provides():
    """The tests below hold each path that runs mock to MOCK_KEY. Mock copies /etc/pki/mock/RPM-GPG-KEY-* into the bootstrap chroot,
    where dnf runs. Its bind-mount plugin does not run there, so a key under
    /keys is not readable (docs/troubleshooting.md, Curl37)."""
    for path in MOCK_CONFIGS:
        if path.name.startswith("alma10"):
            continue  # signed-candidate configs, staged by their own runner
        repos = mock_repos(path)
        for section in repos.sections():
            if repos[section].get("baseurl", "").startswith(HOST):
                assert repos[section]["gpgkey"] == f"file://{MOCK_KEY}", path.name


# Every file that runs mock, and the test that holds it to providing the key.
MOCK_PATHS = {
    "justfile": "test_just_build_provides_the_key_for_a_config_of_ours",
    "scripts/build-local.sh": "test_build_local_mounts_the_key_where_it_runs_mock",
    "scripts/lib/build-chain/mock.sh": "test_the_host_mock_backend_installs_the_key",
    "scripts/lib/build-chain/podman.sh": "test_the_podman_backend_mounts_the_key",
}


def test_no_path_runs_mock_without_a_key_test():
    files = [ROOT / "justfile", *SCRIPTS, *(ROOT / ".github").rglob("*.yml")]
    runs_mock = {
        path.relative_to(ROOT).as_posix() for path in files
        if any(re.search(r"(?:^|[\s;&|])mock +(?:-r|--|\$)", line)
               for line in script_lines(path.read_text(encoding="utf-8")))}
    assert runs_mock == set(MOCK_PATHS)
    assert all(name in globals() for name in MOCK_PATHS.values())


def test_the_podman_backend_mounts_the_key():
    backend = (ROOT / "scripts/lib/build-chain/podman.sh").read_text(encoding="utf-8")
    assert f'-v "${{REPO_ROOT}}/public.gpg:{MOCK_KEY}:ro,Z"' in backend


def test_build_local_mounts_the_key_where_it_runs_mock(tmp_path):
    """Run the script against a stub podman and read the mock invocation."""
    project = tmp_path / "project"
    for name in ("scripts", "mock", "src", "build/SRPMS", "bin"):
        (project / name).mkdir(parents=True)
    shutil.copy(ROOT / "scripts/build-local.sh", project / "scripts")
    (project / "mock/fedora-eln-ci.cfg").touch()
    (project / "src/demo.spec").touch()
    (project / "build/SRPMS/demo-1-1.src.rpm").touch()
    calls = tmp_path / "calls"
    stub = project / "bin/podman"
    stub.write_text('#!/bin/bash\n[ "$1" = images ] && echo mock-builder:fedora-43\n'
                    f'printf "%s\\0" "$*" >> "{calls}"\n', encoding="utf-8")
    stub.chmod(0o755)
    subprocess.run(
        ["bash", "scripts/build-local.sh", "demo", "fedora-eln-ci"], cwd=project,
        env={**os.environ, "PATH": f"{project / 'bin'}:{os.environ['PATH']}"},
        check=True, capture_output=True)
    [mock_run] = [c for c in calls.read_text(encoding="utf-8").split("\0") if "--init" in c]
    assert "--configdir=/workspace/mock" in mock_run
    assert f"-v {project}/public.gpg:{MOCK_KEY}:ro" in mock_run


def ensure_mock_key(destination: Path | str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c",
         'source scripts/lib/build-chain/mock.sh; ensure_mock_key "$1"',
         "bash", str(destination)],
        cwd=ROOT, env={**os.environ, "REPO_ROOT": str(ROOT)},
        capture_output=True, text=True)


def test_the_host_mock_backend_installs_the_key(tmp_path):
    key = tmp_path / "pki" / "RPM-GPG-KEY-tunaos"
    committed = (ROOT / "public.gpg").read_bytes()
    result = ensure_mock_key(key)
    assert result.returncode == 0, result.stderr
    assert key.read_bytes() == committed
    assert key.stat().st_mode & 0o777 == 0o644  # mock drops privileges

    key.write_text("a key from before a rotation", encoding="utf-8")
    assert ensure_mock_key(key).returncode == 0
    assert key.read_bytes() == committed

    module = (ROOT / "scripts/lib/build-chain/mock.sh").read_text(encoding="utf-8")
    assert f'"${{1:-{MOCK_KEY}}}"' in module
    # Before any package starts: the packages build in parallel.
    chain = script_lines((ROOT / "scripts/build-chain.sh").read_text(encoding="utf-8"))
    [mock_check] = [line for line in chain if line.startswith("mock)") and "command -v" in line]
    assert "ensure_mock_key || exit 1" in mock_check


def test_the_host_mock_backend_says_how_to_install_a_key_it_cannot(tmp_path):
    # A file where the directory should be fails for root too.
    (tmp_path / "pki").write_text("", encoding="utf-8")
    key = tmp_path / "pki" / "RPM-GPG-KEY-tunaos"
    result = ensure_mock_key(key)
    assert result.returncode != 0
    assert f"sudo install -D -m 0644 {ROOT}/public.gpg {key}" in result.stderr


def test_just_build_provides_the_key_for_a_config_of_ours():
    recipe = (ROOT / "justfile").read_text(encoding="utf-8").split("\nbuild target:\n", 1)[1]
    recipe = recipe.split("\n# ", 1)[0]
    guard = recipe.index('if [ -f "mock/{{target}}.cfg" ]; then')
    assert guard < recipe.index("ensure_mock_key") < recipe.index("mock -r")


def test_the_mock_runner_image_carries_the_key_its_baked_configs_name():
    containerfile = (ROOT / "mock/Containerfile").read_text(encoding="utf-8")
    assert f"COPY --chmod=0644 --from=repo public.gpg {MOCK_KEY}\n" in containerfile
    # The build context is mock/, so the key comes from a second one.
    assert "--build-context repo=." in containerfile
    workflow = (ROOT / ".github/workflows/build-mock-runner.yml").read_text(encoding="utf-8")
    builds = workflow.split("podman build ")[1:]
    assert builds and all("--build-context repo=. " in b.split("podman push", 1)[0] for b in builds)
    assert "- 'public.gpg'\n" in workflow


@pytest.mark.parametrize("script", [RUNNER, VERIFIER], ids=lambda p: p.name)
def test_every_key_a_container_names_is_mounted(script):
    seen = 0
    for block in script.read_text(encoding="utf-8").split("docker run")[1:]:
        for key in set(re.findall(r"/keys/tunaos-public\.\w+", block.split("bash -lc", 1)[-1]
                                  if "bash -lc" in block else "")):
            assert f'--volume "$PWD/public.gpg:{key}:ro"' in block, key
            seen += 1
        # apt ignores an armored key unless its name ends in .asc.
        assert "signed-by=/keys/tunaos-public.gpg" not in block
    assert seen, "no container names the key"
    assert (ROOT / "public.gpg").read_text(encoding="utf-8").startswith("-----BEGIN PGP")


def test_the_dnf_build_root_checks_the_published_packages():
    text = RUNNER.read_text(encoding="utf-8")
    stanza = text[text.index('echo "baseurl=${published_url}"'):]
    stanza = stanza[:stanza.index("/etc/yum.repos.d/tunaos-published.repo")]
    assert 'echo "gpgcheck=1"' in stanza
    assert 'echo "gpgkey=file:///keys/tunaos-public.gpg"' in stanza


@pytest.mark.parametrize("script", [RUNNER, VERIFIER], ids=lambda p: p.name)
def test_zypper_never_trusts_a_key_the_published_repo_offers(script):
    """--gpg-auto-import-keys accepts the key a repository serves beside its
    index, which would undo --gpgcheck-strict. --no-gpg-checks turns every
    check off."""
    lines = script_lines(script.read_text(encoding="utf-8"))
    added = next(i for i, line in enumerate(lines)
                 if "addrepo" in line and "file://" not in line)
    assert "export ZYPPER_GPG_AUTO_IMPORT=0" in lines[:added]
    assert not any("--no-gpg-checks" in line for line in lines)


# --- the gate notices -------------------------------------------------------


@pytest.mark.parametrize("change,expected", [
    ({"gpgcheck": "0"}, "gpgcheck is not 1"),
    ({"gpgkey": ""}, "no gpgkey"),
    ({"repo_gpgcheck": "0"}, "repo_gpgcheck is not 1"),
])
def test_a_weakened_stanza_is_reported(change, expected):
    good = {"baseurl": f"{HOST}a/b/", "gpgcheck": "1", "gpgkey": "k", "repo_gpgcheck": "1"}
    assert stanza_problems(good) == []
    assert any(expected in p for p in stanza_problems({**good, **change}))
    assert stanza_problems({**good, "repo_gpgcheck": "0"}, {"a/b": "reason"}) == []
    assert stanza_problems({**good, **change, "baseurl": "file:///local-repo/"}) == []


@pytest.mark.parametrize("line", [
    'printf "deb [trusted=yes] %s ./" "$url"',
    'printf "deb [arch=amd64] %s ./" "$url"',
    'rpm --import k\nzypper addrepo --no-gpgcheck \\\n  "$url" x',
    'zypper addrepo --gpgcheck-strict "$url" x',
])
def test_a_weakened_script_line_is_reported(line):
    assert script_problems(line)


@pytest.mark.parametrize("line", [
    'printf "deb [trusted=yes] file:/repo ./"',
    'printf "deb [signed-by=/keys/k.asc] %s ./" "$url"',
    'zypper addrepo --no-gpgcheck "file://$repo" x',
    'rpm --import k\nzypper addrepo --gpgcheck-strict \\\n  "$url" x',
])
def test_a_checked_or_local_script_line_passes(line):
    assert script_problems(line) == []
