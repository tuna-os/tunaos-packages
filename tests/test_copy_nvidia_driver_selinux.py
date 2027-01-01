"""The EL10 nvidia-driver-selinux copy: verified, unmodified, never older (tunaOS#6060)."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from module_loader import load_script  # noqa: E402

copier = load_script("copy_nvidia_driver_selinux", "copy-nvidia-driver-selinux.py")
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/copy-nvidia-driver-selinux.yml").read_text())
RPM_BYTES = b"binary rpm"
SRPM_BYTES = b"source rpm"


def primary(*releases: str, sha: str | None = None) -> bytes:
    rows = "".join(
        f"""<package type="rpm"><name>nvidia-driver-selinux</name><arch>noarch</arch>
        <version epoch="0" ver="0.1" rel="{rel}"/>
        <checksum type="sha256" pkgid="YES">{sha or hashlib.sha256(RPM_BYTES).hexdigest()}</checksum>
        <location href="nvidia-driver-selinux-0.1-{rel}.noarch.rpm"/>
        <format><rpm:sourcerpm>nvidia-driver-selinux-0.1-{rel}.src.rpm</rpm:sourcerpm></format>
        </package>""" for rel in releases)
    return (f'<metadata xmlns="http://linux.duke.edu/metadata/common" '
            f'xmlns:rpm="http://linux.duke.edu/metadata/rpm">{rows}</metadata>').encode()


@pytest.fixture(autouse=True)
def restore_dist(monkeypatch):
    """`select` changes module globals; give each test the EL10 default back."""
    monkeypatch.setattr(copier, "DIST", copier.DIST)
    monkeypatch.setattr(copier, "BASE", copier.BASE)


def test_the_fedora_44_copy_is_selected_by_dist():
    copier.select("fc44")
    assert (copier.DIST, copier.BASE) == ("fc44", "https://negativo17.org/repos/nvidia/fedora-44")


@pytest.fixture
def site(monkeypatch):
    """A fake negativo17.org; `indexes` maps an architecture to its primary index."""
    indexes = {arch: primary("3.el10") for arch in copier.ARCHES}

    def fetch(url, **_):
        folder, name = url.removeprefix(copier.BASE + "/").split("/", 1)
        if folder in indexes:
            packed = gzip.compress(indexes[folder], mtime=0)
            if name == "repodata/repomd.xml":
                return (f'<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
                        f'<checksum type="sha256">{hashlib.sha256(packed).hexdigest()}</checksum>'
                        f'<location href="repodata/primary.xml.gz"/></data></repomd>').encode()
            if name == "repodata/primary.xml.gz":
                return packed
        return SRPM_BYTES if folder == "SRPMS" else RPM_BYTES

    def verify(path, source):
        release = path.name.removeprefix("nvidia-driver-selinux-0.1-").split(f".{copier.DIST}")[0]
        return {"EPOCHNUM": "0", "VERSION": "0.1", "RELEASE": f"{release}.{copier.DIST}"}

    monkeypatch.setattr(copier, "fetch", fetch)
    monkeypatch.setattr(copier, "verify", verify)
    return indexes


def test_the_newest_package_and_its_source_are_staged_unmodified(site, tmp_path):
    for arch in site:
        site[arch] = primary("3.el10", "10.el10", "9.el10")
    provenance = copier.stage(tmp_path / "repo")
    assert provenance["evr"] == "0:0.1-10.el10"
    files = {p.name: p.read_bytes() for p in (tmp_path / "repo").iterdir()}
    assert files.pop("provenance.json") == (
        json.dumps(provenance, indent=2, sort_keys=True) + "\n").encode()
    assert files == {"nvidia-driver-selinux-0.1-10.el10.noarch.rpm": RPM_BYTES,
                     "nvidia-driver-selinux-0.1-10.el10.src.rpm": SRPM_BYTES}
    for name, data in files.items():
        assert provenance["files"][name]["sha256"] == hashlib.sha256(data).hexdigest()
        assert provenance["files"][name]["url"].startswith(copier.BASE)


def test_the_fedora_44_package_is_staged_from_fedora_44(site, tmp_path, monkeypatch):
    urls = []
    fetch = copier.fetch
    monkeypatch.setattr(copier, "fetch", lambda url, **kw: urls.append(url) or fetch(url, **kw))
    copier.select("fc44")
    for arch in site:
        site[arch] = primary("3.fc44")
    provenance = copier.stage(tmp_path / "repo")
    assert provenance["evr"] == "0:0.1-3.fc44"
    assert sorted(p.name for p in (tmp_path / "repo").iterdir()) == [
        "nvidia-driver-selinux-0.1-3.fc44.noarch.rpm",
        "nvidia-driver-selinux-0.1-3.fc44.src.rpm", "provenance.json"]
    assert urls and all(url.startswith("https://negativo17.org/repos/nvidia/fedora-44/")
                        for url in urls)


def test_main_takes_the_dist_from_the_command_line(site, tmp_path, monkeypatch):
    for arch in site:
        site[arch] = primary("3.fc44")
    monkeypatch.setattr("sys.argv", ["copy", "--dist", "fc44", "--output", str(tmp_path / "repo")])
    assert copier.main() == 0
    assert (tmp_path / "repo/nvidia-driver-selinux-0.1-3.fc44.noarch.rpm").exists()
    assert copier.DIST == "fc44"


def test_architectures_that_disagree_are_refused(site, tmp_path):
    site["aarch64"] = primary("4.el10")
    with pytest.raises(copier.CopyError, match="different packages"):
        copier.stage(tmp_path / "repo")


def test_bytes_that_differ_from_the_index_are_refused(site, tmp_path):
    for arch in site:
        site[arch] = primary("3.el10", sha="0" * 64)
    with pytest.raises(copier.CopyError, match="checksum differs"):
        copier.stage(tmp_path / "repo")


def test_an_older_or_silently_changed_package_is_refused(site, tmp_path):
    live = copier.stage(tmp_path / "live")
    assert copier.stage(tmp_path / "same", live) == live
    with pytest.raises(copier.CopyError, match="older than the copy"):
        copier.stage(tmp_path / "older", live | {"evr": "0:0.1-4.el10"})
    with pytest.raises(copier.CopyError, match="without a new version"):
        copier.stage(tmp_path / "changed", live | {"files": {}})


def test_an_outage_is_one_error_and_no_traceback(monkeypatch, tmp_path, capsys):
    def refused(*_, **__):
        raise ConnectionRefusedError("refused")
    monkeypatch.setattr(copier.urllib.request, "urlopen", refused)
    monkeypatch.setattr(copier.time, "sleep", lambda _: None)
    monkeypatch.setattr("sys.argv", ["copy", "--output", str(tmp_path / "repo")])
    assert copier.main() == 1
    assert "refused" in capsys.readouterr().err
    assert not (tmp_path / "repo").exists()


@pytest.mark.parametrize("dist,output,tags,ok", [
    ("el10", "x.rpm: digests signatures OK\n", "noarch|GPL-3.0-only|3.el10", True),
    ("fc44", "x.rpm: digests signatures OK\n", "noarch|GPL-3.0-only|3.fc44", True),
    ("fc44", "x.rpm: digests signatures OK\n", "noarch|GPL-3.0-only|3.el10", False),
    ("el10", "x.rpm: digests signatures OK\n", "noarch|GPL-3.0-only|3.fc44", False),
    ("el10", "x.rpm: digests OK\n", "noarch|GPL-3.0-only|3.el10", False),
    ("el10", "x.rpm: digests SIGNATURES NOT OK\n", "noarch|GPL-3.0-only|3.el10", False),
    ("el10", "x.rpm: digests signatures OK\n", "x86_64|GPL-3.0-only|3.el10", False),
    ("el10", "x.rpm: digests signatures OK\n", "noarch|Proprietary|3.el10", False),
    ("fc44", "x.rpm: digests signatures OK\n", "noarch|Proprietary|3.fc44", False),
])
def test_only_the_signed_and_approved_package_passes(monkeypatch, tmp_path, dist, output, tags, ok):
    copier.select(dist)
    arch, licence, release = tags.split("|")

    def run(command, **_):
        stdout = output if "--checksig" in command else (
            f"nvidia-driver-selinux|0|0.1|{release}|{arch}|{licence}" if "-qp" in command else "")
        return subprocess.CompletedProcess(command, 0, stdout, "")
    monkeypatch.setattr(copier, "key_fingerprints", lambda: [copier.FINGERPRINT])
    monkeypatch.setattr(copier.subprocess, "run", run)
    if ok:
        assert copier.verify(tmp_path / "x.rpm", False)["NAME"] == copier.PACKAGE
    else:
        with pytest.raises(copier.CopyError):
            copier.verify(tmp_path / "x.rpm", False)


@pytest.mark.skipif(shutil.which("gpg") is None, reason="needs gpg")
def test_the_committed_key_is_the_expected_one():
    assert copier.key_fingerprints() == [copier.FINGERPRINT]


def test_the_tag_moves_last_and_only_on_main():
    publish = WORKFLOW["jobs"]["publish"]
    assert "refs/heads/main" in publish["if"] and "pull_request" in publish["if"]
    script = publish["steps"][-1]["run"]
    order = [script.index(step) for step in
             ("oras cp", "cosign sign", "oras_distribution.py pull", "diff -r", "oras tag")]
    assert order == sorted(order)
    # A push to the tag itself would replace the good copy before the checks.
    commands = re.sub(r"\\\n\s*", " ", script).splitlines()
    pushes = [line for line in commands if "oras cp" in line]
    assert pushes and all(line.rstrip().endswith('"${image}:${TAG}-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"')
                          for line in pushes)


def test_both_copies_are_built_and_published_per_dist():
    for name in ("copy", "publish"):
        job = WORKFLOW["jobs"][name]
        assert job["strategy"]["matrix"]["dist"] == ["el10", "fc44", "fc45"]
        assert job["env"]["TAG"] == "nvidia-driver-selinux-${{ matrix.dist }}"
    copy = WORKFLOW["jobs"]["copy"]["steps"]
    assert '--dist "${{ matrix.dist }}"' in next(s for s in copy if s.get("id") == "stage")["run"]
    for job in ("copy", "publish"):
        artifacts = [s["with"]["name"] for s in WORKFLOW["jobs"][job]["steps"]
                     if s.get("uses", "").startswith(("actions/upload-artifact", "actions/download-artifact"))]
        assert artifacts == ["nvidia-driver-selinux-${{ matrix.dist }}"]


def test_publishing_skips_a_digest_that_is_already_live():
    script = WORKFLOW["jobs"]["publish"]["steps"][-1]["run"]
    live = script.index('oras manifest fetch --descriptor "${image}:${TAG}"')
    assert script.index("exit 0") > live
    assert live < script.index("oras cp") and live < script.index("oras login")


def publish(tmp_path, failures: int):
    """Run the publish step; each registry command fails `failures` times first."""
    fakes = {
        "oras": 'echo "oras $1" >> log; [[ $1 = login ]] && exit; n=$(grep -c "oras $1" log)\n'
                f'((n > {failures})) || {{ echo "sha256:x: not found" >&2; exit 1; }}',
        "cosign": 'echo "cosign $1" >> log',
        "python3": '[[ $2 != prepare ]] || echo sha256:x',
        "diff": "", "sleep": "",
    }
    for name, body in fakes.items():
        (tmp_path / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "GITHUB_REPOSITORY_OWNER": "tuna-os", "TAG": "live", "EXPECTED": "sha256:x",
           "GH_TOKEN": "t", "GITHUB_ACTOR": "a", "RUNNER_TEMP": str(tmp_path), "IDENTITY": "i", "GITHUB_RUN_ID": "1",
           "GITHUB_RUN_ATTEMPT": "1", "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    script = WORKFLOW["jobs"]["publish"]["steps"][-1]["run"]
    result = subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    return result.returncode, (tmp_path / "log").read_text().split("\n")


def test_a_registry_that_answers_not_found_once_does_not_stop_the_publication(tmp_path):
    """GHCR did that for a manifest it had just stored (run 51203420457)."""
    code, log = publish(tmp_path, failures=1)
    assert code == 0
    assert log.count("oras tag") == 2


def test_a_registry_that_keeps_failing_leaves_the_live_tag_alone(tmp_path):
    code, log = publish(tmp_path, failures=9)
    assert code != 0
    assert "cosign sign" not in log and "oras tag" not in log


def test_a_failed_refresh_is_reported():
    report = WORKFLOW["jobs"]["report"]
    assert report["if"].startswith("always()")
    assert set(report["needs"]) == {"copy", "publish"}
    assert "schedule" in WORKFLOW[True]
