"""Every published build-chain family index is also an OCI image, by digest.

Maintainer directive, 2026-09-03: no more COPR -- build in GitHub like
projectbluefin/utah-packages (#673). The building half was already true: the
GNOME 50 tier is made by package-factory.yml in a CentOS Stream 10 mock root.
What utah-packages adds is how the result is CONSUMED: an OCI image whose
only content is the createrepo output, pinned by digest, bind-mounted into
the consumer's build. tunaOS already consumes utah-packages that way for
hummingbird:gnome; these tests pin that this publisher gives tunaOS the same
handle for EL10.

The properties, each with the reason it is not optional:

  same bytes      The image is built from `repo/` AFTER the R2 sync-up, so
                  the digest and https://repo.tunaos.org/<r2_path>/ name one
                  index. Publishing before the sync (or from `staged/`)
                  would let the two drift on the first partial failure.
  one tag per     The tag is the cell id (gnome50-el10-x86_64): one image
  cell            per family and architecture, never a shared `latest` that
                  a second family could overwrite.
  no dry-run push A dry run must not publish anything, in either channel.
  signed          cosign, keyless, over the digest -- which is why the job
                  needs id-token: write, and packages: write for the push.
"""

from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "publish-build-chain-rpms.yml"
DOC = ROOT / "docs" / "PACKAGE_FACTORY.md"

IMAGE = "ghcr.io/${{ github.repository_owner }}/tunaos-packages"


@pytest.fixture(scope="module")
def publish() -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc["jobs"]["publish"]


@pytest.fixture(scope="module")
def steps(publish) -> list[dict]:
    return publish["steps"]


def _index(steps, name: str) -> int:
    names = [s.get("name") for s in steps]
    assert name in names, f"step {name!r} not found; have {names}"
    return names.index(name)


def _step(steps, name: str) -> dict:
    return steps[_index(steps, name)]


def test_the_publish_job_can_push_and_sign(publish):
    perms = publish["permissions"]
    assert perms.get("packages") == "write", "the OCI push needs packages: write"
    assert perms.get("id-token") == "write", "keyless cosign needs id-token: write"


def test_the_image_is_built_from_the_synced_tree_after_the_sync_up(steps):
    oci = _step(steps, "Publish the family index as an OCI image")
    assert "bash scripts/publish-repo-oci-image.sh repo " in oci["run"], (
        "the image must carry repo/, the tree R2 now serves"
    )
    script = (ROOT / "scripts" / "publish-repo-oci-image.sh").read_text(encoding="utf-8")
    assert "s,^${name},repository," in script, "the tree lands at /repository"


def test_the_layer_is_written_once_not_through_container_storage(steps):
    """Run 43641087208: `podman build` with COPY held repo/, the container
    layer and the commit blob on one disk; the 32 GB hummingbird prefix
    filled the runner. The layer must be one tar in an OCI layout, streamed
    to the registry by skopeo."""
    oci = _step(steps, "Publish the family index as an OCI image")
    code = "\n".join(
        line for line in oci["run"].splitlines() if not line.lstrip().startswith("#")
    )
    assert "COPY repo" not in code and " build " not in code and " push " not in code
    script = (ROOT / "scripts" / "publish-repo-oci-image.sh").read_text(encoding="utf-8")
    assert 'skopeo copy --authfile "${authfile}" --digestfile "${digestfile}"' in script
    assert "application/vnd.oci.image.layer.v1.tar" in script
    assert _index(steps, "Push the repo to GHCR") < _index(steps, "Publish the family index as an OCI image"), (
        "publish the image after the served prefix is pushed, so digest and https name one index"
    )


def test_one_tag_per_cell_never_a_shared_latest(steps):
    oci = _step(steps, "Publish the family index as an OCI image")
    assert oci["env"]["IMAGE"] == IMAGE
    assert oci["env"]["TAG"] == "${{ matrix.id }}"
    assert "latest" not in oci["run"]


def test_the_digest_is_what_consumers_are_told_to_pin(steps):
    oci = _step(steps, "Publish the family index as an OCI image")
    assert oci.get("id") == "oci"
    assert 'echo "digest=${digest}" >> "$GITHUB_OUTPUT"' in oci["run"]
    assert "image-versions.yaml" in oci["run"], "the summary must say where tunaOS pins it"
    assert "/repository" in oci["run"]


def test_a_dry_run_publishes_nothing_in_either_channel(steps):
    assert _step(steps, "Install cosign").get("if") == "${{ !inputs.dry_run }}"
    # The image is r2 only: its tag is the ORAS channel of an admitted cell.
    for name in ("Publish the family index as an OCI image", "Sign the published image"):
        assert _step(steps, name).get("if") == (
            "${{ !inputs.dry_run && inputs.distribution == 'r2' }}"), f"{name} runs on a dry run"
    # The live origin is GHCR (docs/R2-GHCR-MIGRATION.md); its writer still
    # needs a real run.
    assert _step(steps, "Push the repo to GHCR").get("if") == "${{ !inputs.dry_run }}"


def test_the_image_is_signed_by_digest(steps):
    sign = _step(steps, "Sign the published image")
    assert "cosign sign" in sign["run"]
    assert sign["env"]["STEPS_OCI_OUTPUTS_DIGEST"] == "${{ steps.oci.outputs.digest }}"
    assert '@${STEPS_OCI_OUTPUTS_DIGEST}"' in sign["run"]
    assert (
        _index(steps, "Install cosign")
        < _index(steps, "Push the repo to GHCR")
        < _index(steps, "Publish the family index as an OCI image")
        < _index(steps, "Sign the published image")
    )


def test_the_shared_login_reaches_both_podman_and_cosign(steps):
    """cosign reads the Docker config, podman its own authfile; the login must
    land where both look or the signature step 401s after a successful push."""
    oci = _step(steps, "Publish the family index as an OCI image")
    sign = _step(steps, "Sign the published image")
    assert oci["env"]["DOCKER_CONFIG"] == sign["env"]["DOCKER_CONFIG"]
    assert '--authfile "${DOCKER_CONFIG}/config.json"' in oci["run"]


def test_the_factory_doc_says_what_the_image_is_for():
    text = DOC.read_text(encoding="utf-8")
    assert "ghcr.io/tuna-os/tunaos-packages:gnome50-el10-x86_64" in text
    assert "image-versions.yaml" in text
    # The live endpoint does not move: the doc must keep saying so.
    assert "not as the\nlive DNF/APT/Pacman endpoint" in text


def test_the_image_leads_with_a_small_metadata_layer(tmp_path):
    """The utah-packages contract (its publish-repository.yml): layers[0]
    holds only repository/repodata, so a consumer can resolve against the
    index without pulling the multi-GB RPM payload; the payload layers after it
    hold the whole tree, repodata repeated, so /repository bind-mounts whole.
    A tree under the layer bound needs only one of them."""
    import hashlib
    import json
    import os
    import shutil
    import subprocess
    import tarfile

    if shutil.which("tar") is None:
        pytest.skip("needs tar")
    repo = tmp_path / "repo"
    (repo / "repodata").mkdir(parents=True)
    (repo / "repodata" / "repomd.xml").write_text("<repomd/>", encoding="utf-8")
    (repo / "build-chain").mkdir()
    (repo / "build-chain" / "a-1-1.x86_64.rpm").write_bytes(b"\0" * 4096)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "skopeo"
    fake.write_text('#!/bin/sh\nprintf sha256:fake > "$5"\n', encoding="utf-8")
    fake.chmod(0o755)
    layout = tmp_path / "layout"
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    subprocess.run(
        ["bash", str(ROOT / "scripts" / "publish-repo-oci-image.sh"), str(repo),
         "ghcr.io/example/x:t", str(tmp_path / "auth.json"), str(tmp_path / "digest"),
         str(layout)],
        check=True, env=env,
    )
    blobs = layout / "blobs" / "sha256"
    index = json.loads((layout / "index.json").read_text(encoding="utf-8"))
    manifest = json.loads((blobs / index["manifests"][0]["digest"][7:]).read_text(encoding="utf-8"))
    config = json.loads((blobs / manifest["config"]["digest"][7:]).read_text(encoding="utf-8"))
    layers = manifest["layers"]
    assert len(layers) == 2
    # FROM scratch: no base, so data, not a runnable image.
    assert config["config"] == {}
    assert config["rootfs"]["diff_ids"] == [layer["digest"] for layer in layers]
    names = []
    for layer in layers:
        data = (blobs / layer["digest"][7:]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == layer["digest"][7:]
        assert len(data) == layer["size"]
        with tarfile.open(blobs / layer["digest"][7:]) as tar:
            names.append({m.name for m in tar.getmembers() if m.isfile()})
    assert names[0] == {"repository/repodata/repomd.xml"}
    assert names[1] == {"repository/repodata/repomd.xml", "repository/build-chain/a-1-1.x86_64.rpm"}


def test_an_index_without_repodata_is_refused(tmp_path):
    import subprocess

    (tmp_path / "repo").mkdir()
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "publish-repo-oci-image.sh"), str(tmp_path / "repo"),
         "ghcr.io/example/x:t", "a", "d", str(tmp_path / "layout")],
        capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "repomd.xml is missing" in result.stderr


def test_oci_image_records_target_arch_not_runner_arch(tmp_path):
    import json
    import os
    import subprocess

    repo = tmp_path / "repo"
    (repo / "repodata").mkdir(parents=True)
    (repo / "repodata" / "repomd.xml").write_text("<repomd/>", encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "skopeo"
    fake.write_text('#!/bin/sh\nprintf sha256:fake > "$5"\n', encoding="utf-8")
    fake.chmod(0o755)
    layout = tmp_path / "layout"
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "REPO_ARCH": "aarch64"}
    subprocess.run(
        ["bash", str(ROOT / "scripts" / "publish-repo-oci-image.sh"), str(repo),
         "ghcr.io/example/x:t", str(tmp_path / "auth.json"), str(tmp_path / "digest"),
         str(layout)],
        check=True, env=env,
    )
    blobs = layout / "blobs" / "sha256"
    index = json.loads((layout / "index.json").read_text(encoding="utf-8"))
    manifest = json.loads((blobs / index["manifests"][0]["digest"][7:]).read_text(encoding="utf-8"))
    config = json.loads((blobs / manifest["config"]["digest"][7:]).read_text(encoding="utf-8"))
    assert config["architecture"] == "arm64"


def test_publish_workflow_passes_matrix_arch_to_oci_image(steps):
    oci = _step(steps, "Publish the family index as an OCI image")
    assert oci["env"].get("REPO_ARCH") == "${{ matrix.architecture }}"


def _publish(tmp_path, repo, **extra_env):
    """Run the publisher with a skopeo that uploads nothing."""
    import os
    import subprocess

    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "skopeo"
    fake.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$SKOPEO_ARGS"\nprintf sha256:fake > "$5"\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
           "SKOPEO_ARGS": str(tmp_path / "skopeo.args"), **extra_env}
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "publish-repo-oci-image.sh"), str(repo),
         "ghcr.io/example/x:t", str(tmp_path / "auth.json"), str(tmp_path / "digest"),
         str(tmp_path / "layout")],
        capture_output=True, text=True, env=env,
    )


def _sample_repo(tmp_path):
    repo = tmp_path / "repo"
    files = {
        "repodata/repomd.xml": b"<repomd/>",
        "build-chain/a-1-1.rpm": b"a" * 4000,
        "build-chain/b-1-1.rpm": b"b" * 4000,
        "build-chain/big-1-1.rpm": b"B" * 30000,
        "build-chain/c 1-1.rpm": b"c" * 4000,
        "build-chain/d-1-1.rpm": b"d" * 4000,
        "z/e-1-1.rpm": b"e" * 4000,
    }
    for rel, data in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(data)
    return repo, files


def test_a_large_tree_is_split_into_bounded_payload_layers(tmp_path):
    """Publish run 51010366112: hummingbird-aarch64 went up as one layer of
    about 23 GB and GHCR answered 504; it documents 10 GB per layer and 10
    minutes per upload."""
    import json
    import tarfile

    bound = 10000
    repo, files = _sample_repo(tmp_path)
    result = _publish(tmp_path, repo, REPO_OCI_LAYER_BYTES=str(bound))
    assert result.returncode == 0, result.stderr

    layout = tmp_path / "layout"
    blobs = layout / "blobs" / "sha256"
    index = json.loads((layout / "index.json").read_text(encoding="utf-8"))
    manifest = json.loads((blobs / index["manifests"][0]["digest"][7:]).read_text(encoding="utf-8"))
    config = json.loads((blobs / manifest["config"]["digest"][7:]).read_text(encoding="utf-8"))
    digests = [layer["digest"] for layer in manifest["layers"]]
    assert config["rootfs"]["diff_ids"] == digests

    contents = []
    directories = []
    for layer in manifest["layers"]:
        blob = blobs / layer["digest"][7:]
        assert blob.stat().st_size == layer["size"]
        with tarfile.open(blob) as tar:
            members = tar.getmembers()
            contents.append({m.name: tar.extractfile(m).read() for m in members if m.isfile()})
            directories.append([m.name for m in members if m.isdir()])
            assert len(contents[-1]) + len(directories[-1]) == len(members)

    assert set(contents[0]) == {"repository/repodata/repomd.xml"}
    payload = contents[1:]
    assert len(payload) > 1
    names = [name for layer in payload for name in layer]
    assert len(names) == len(set(names)), "a file is in two payload layers"
    union = {name: data for layer in payload for name, data in layer.items()}
    assert union == {f"repository/{rel}": data for rel, data in files.items()}
    for layer in payload:
        assert layer, "an empty payload layer"
        # The bound is on file bytes; tar headers and padding come on top.
        assert len(layer) == 1 or sum(map(len, layer.values())) <= bound
    assert [set(layer) for layer in payload if "repository/build-chain/big-1-1.rpm" in layer] == [
        {"repository/build-chain/big-1-1.rpm"}
    ]
    assert sorted(directories[1]) == [
        "repository", "repository/build-chain", "repository/repodata", "repository/z",
    ]
    assert not any(directories[2:])

    # Nothing but the image is left in the layout: no second copy of the tree.
    assert {p.name for p in layout.iterdir()} == {"blobs", "index.json", "oci-layout"}
    assert len(list(blobs.iterdir())) == len(digests) + 2
    args = (tmp_path / "skopeo.args").read_text(encoding="utf-8").splitlines()
    assert args[args.index("--retry-times") + 1] == "3"


@pytest.mark.parametrize("bound", ["", "0", "-1", "2GB", "1.5", "010", "9" * 30])
def test_an_invalid_layer_bound_is_refused(tmp_path, bound):
    repo, _ = _sample_repo(tmp_path)
    result = _publish(tmp_path, repo, REPO_OCI_LAYER_BYTES=bound)
    assert result.returncode != 0
    assert "REPO_OCI_LAYER_BYTES" in result.stderr
    assert not (tmp_path / "skopeo.args").exists()


def test_a_failed_tar_publishes_nothing(tmp_path):
    """tar exits non-zero but still writes an archive when it cannot read a
    file; that layer would silently lack it."""
    import shutil

    repo, _ = _sample_repo(tmp_path)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "tar"
    fake.write_text(f'#!/bin/sh\n{shutil.which("tar")} "$@"\nexit 2\n', encoding="utf-8")
    fake.chmod(0o755)
    assert _publish(tmp_path, repo).returncode != 0
    assert not (tmp_path / "skopeo.args").exists()
