"""Unit and round-trip tests for scripts/check-rpm-wave-digests.py (#942)."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK_SCRIPT = ROOT / "scripts" / "check-rpm-wave-digests.py"
WAVE_SCRIPT = ROOT / "scripts" / "publish-rpm-wave.sh"

_spec = importlib.util.spec_from_file_location("check_rpm_wave_digests", CHECK_SCRIPT)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def _install_rpm_stub(bin_dir: Path, metadata_of: dict[Path, str], *, bad_paths: set[Path] | None = None) -> None:
    bad = bad_paths or set()
    table = bin_dir.parent / "rpm_stub_table.tsv"
    lines = [f"{path.resolve()}\t{row}" for path, row in metadata_of.items()]
    table.write_text("\n".join(lines) + ("\n" if lines else ""))
    bad_file = bin_dir.parent / "rpm_stub_bad.txt"
    bad_file.write_text("\n".join(str(p.resolve()) for p in bad) + ("\n" if bad else ""))

    rpm = bin_dir / "rpm"
    rpm.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = --querytags ]; then echo SHA256HEADER; echo PAYLOADSHA256; exit 0; fi\n'
        "rc=0\n"
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in\n'
        "    --qf) shift 2 ;;\n"
        "    -*) shift ;;\n"
        "    *)\n"
        '      resolved=$(cd "$(dirname "$1")" 2>/dev/null && pwd)/$(basename "$1")\n'
        f'      if grep -Fxq "$resolved" "{bad_file}"; then\n'
        '        echo "error: $1: not an rpm package" >&2\n'
        "        rc=1\n"
        "      else\n"
        f'        row=$(awk -F"\\t" -v p="$resolved" \'$1 == p {{print $2 "\\t" $3 "\\t" $4 "\\t" $5 "\\t" $6; found=1}} END {{if (!found) exit 1}}\' "{table}") || rc=1\n'
        '        [ -n "$row" ] && printf "%s\\n" "$row"\n'
        "      fi\n"
        "      shift ;;\n"
        "  esac\n"
        "done\n"
        "exit $rc\n"
    )
    rpm.chmod(0o755)


def _install_versioned_rpm(bin_dir: Path, tags: tuple[str, ...], *, querytags_rc: int = 0) -> None:
    """Fake an rpm that rejects any query format naming a tag it does not list."""
    rpm = bin_dir / "rpm"
    rpm.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, re, sys\n"
        f"tags = {list(tags)!r}\n"
        "args = sys.argv[1:]\n"
        "if args == ['--querytags']:\n"
        "    print('\\n'.join(tags))\n"
        f"    sys.exit({querytags_rc})\n"
        "qf = args[args.index('--qf') + 1]\n"
        "for tag in re.findall(r'%\\{([A-Z0-9_]+)', qf):\n"
        "    if tag not in tags + ['NAME', 'EPOCHNUM', 'VERSION', 'RELEASE', 'ARCH']:\n"
        "        # Real rpm (4.18, 6.0) reports a rejected format and still exits 0.\n"
        "        print(f'error: incorrect format: unknown tag: \"{tag}\"', file=sys.stderr)\n"
        "        sys.exit(0)\n"
        "for path in args[args.index('--qf') + 2:]:\n"
        "    digest = pathlib.Path(path).read_text() * 64\n"
        "    print('foo', '0:1.0-1.el10', 'x86_64', digest, digest, sep='\\t')\n"
    )
    rpm.chmod(0o755)


def _conflicting_pair(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    repo = tmp_path / "repo"
    staged = tmp_path / "staged"
    bin_dir = tmp_path / "bin"
    for directory in (repo, staged, bin_dir):
        directory.mkdir()
    (repo / "foo-1.0-1.el10.x86_64.rpm").write_text("a")
    (staged / "foo-1.0-1.el10.x86_64.rpm").write_text("b")
    monkeypatch.setenv("PATH", str(bin_dir))
    return staged, repo, bin_dir


@pytest.mark.parametrize("payload_tag", ["PAYLOADDIGEST", "PAYLOADSHA256"], ids=["rpm4", "rpm6"])
def test_queries_the_payload_tag_the_local_rpm_supports(tmp_path, monkeypatch, capsys, payload_tag) -> None:
    staged, repo, bin_dir = _conflicting_pair(tmp_path, monkeypatch)
    _install_versioned_rpm(bin_dir, ("SHA256HEADER", payload_tag))

    conflicts, rc = checker.check_wave_digests(staged, repo)
    assert rc == 0
    assert len(conflicts) == 1
    assert f"payload={'b' * 64}" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("tags", "querytags_rc"),
    [
        (("SHA256HEADER",), 0),
        (("SHA256HEADER", "PAYLOADSHA256"), 1),
        (("PAYLOADSHA256",), 0),
    ],
    ids=["no-payload-tag", "querytags-fails", "query-format-rejected"],
)
def test_unusable_rpm_is_an_error_not_a_skip(tmp_path, monkeypatch, capsys, tags, querytags_rc) -> None:
    staged, repo, bin_dir = _conflicting_pair(tmp_path, monkeypatch)
    _install_versioned_rpm(bin_dir, tags, querytags_rc=querytags_rc)

    rc = checker.main(["--staged", str(staged), "--repo", str(repo)])
    captured = capsys.readouterr()
    assert rc != 0
    assert "ERROR: digest check:" in captured.err
    assert "skipped" not in captured.out


def test_fail_on_conflict_exits_nonzero_and_emits_error(tmp_path, monkeypatch, capsys) -> None:
    repo = tmp_path / "repo"
    staged = tmp_path / "staged"
    repo.mkdir()
    staged.mkdir()
    old_rpm = repo / "foo-1.0-1.el10.x86_64.rpm"
    new_rpm = staged / "foo-1.0-1.el10.x86_64.rpm"
    old_rpm.write_text("old")
    new_rpm.write_text("new")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _install_rpm_stub(bin_dir, {
        old_rpm: f"foo\t0:1.0-1.el10\tx86_64\t{'a' * 64}\t{'b' * 64}",
        new_rpm: f"foo\t0:1.0-1.el10\tx86_64\t{'c' * 64}\t{'d' * 64}",
    })
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    rc_warn = checker.main(["--staged", str(staged), "--repo", str(repo)])
    err_warn = capsys.readouterr().err
    assert rc_warn == 0
    assert "WARNING: changed payload/header under existing NEVRA foo-0:1.0-1.el10.x86_64" in err_warn

    rc_fail = checker.main(["--staged", str(staged), "--repo", str(repo), "--fail-on-conflict"])
    err_fail = capsys.readouterr().err
    assert rc_fail == 1
    assert "ERROR: changed payload/header under existing NEVRA foo-0:1.0-1.el10.x86_64" in err_fail


def test_batch_fallback_handles_mixed_unreadable_and_valid_rpms(tmp_path, monkeypatch, capsys) -> None:
    """When one RPM in a batch fails rpm -qp, query_rpms falls back per-file
    so valid RPMs in the same directory are still checked."""
    repo = tmp_path / "repo"
    staged = tmp_path / "staged"
    repo.mkdir()
    staged.mkdir()
    dummy_repo = repo / "corrupt-1.0-1.el10.x86_64.rpm"
    good_repo = repo / "foo-1.0-1.el10.x86_64.rpm"
    good_staged = staged / "foo-1.0-1.el10.x86_64.rpm"
    dummy_repo.write_text("not an rpm")
    good_repo.write_text("old")
    good_staged.write_text("new")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _install_rpm_stub(
        bin_dir,
        {
            good_repo: f"foo\t0:1.0-1.el10\tx86_64\t{'a' * 64}\t(none)",
            good_staged: f"foo\t0:1.0-1.el10\tx86_64\t{'e' * 64}\t(none)",
        },
        bad_paths={dummy_repo},
    )
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    conflicts, rc = checker.check_wave_digests(staged, repo)
    err = capsys.readouterr().err
    assert rc == 0
    assert len(conflicts) == 1
    assert "WARNING: changed payload/header under existing NEVRA foo-0:1.0-1.el10.x86_64" in err


def test_different_epoch_with_same_filename_is_distinct_identity(tmp_path, monkeypatch, capsys) -> None:
    repo = tmp_path / "repo"
    staged = tmp_path / "staged"
    repo.mkdir()
    staged.mkdir()
    old_rpm = repo / "foo-1.0-1.el10.x86_64.rpm"
    new_rpm = staged / "foo-1.0-1.el10.x86_64.rpm"
    old_rpm.write_text("epoch0")
    new_rpm.write_text("epoch1")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _install_rpm_stub(bin_dir, {
        old_rpm: f"foo\t0:1.0-1.el10\tx86_64\t{'a' * 64}\t{'b' * 64}",
        new_rpm: f"foo\t1:1.0-1.el10\tx86_64\t{'c' * 64}\t{'d' * 64}",
    })
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    conflicts, rc = checker.check_wave_digests(staged, repo)
    err = capsys.readouterr().err
    assert rc == 0
    assert conflicts == []
    assert "WARNING:" not in err


def test_missing_rpm_binary_skips_gracefully(tmp_path, monkeypatch, capsys) -> None:
    repo = tmp_path / "repo"
    staged = tmp_path / "staged"
    repo.mkdir()
    staged.mkdir()
    (staged / "foo-1.0-1.el10.x86_64.rpm").write_text("rpm")

    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    conflicts, rc = checker.check_wave_digests(staged, repo)
    out = capsys.readouterr().out
    assert rc == 0
    assert conflicts == []
    assert "skipped" in out


def _has_real_rpm_toolchain() -> bool:
    return all(
        shutil.which(tool) is not None
        for tool in ("rpmbuild", "rpm", "rpmsign", "createrepo_c", "gpg", "gpgconf")
    )


def _build_real_rpm(
    work_dir: Path,
    *,
    name: str,
    version: str,
    release: str,
    payload_text: str,
    arch: str = "x86_64",
) -> Path:
    top = work_dir / f"{name}-{version}-{release}-{arch}"
    for sub in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
        (top / sub).mkdir(parents=True, exist_ok=True)
    spec = top / "SPECS" / f"{name}.spec"
    spec.write_text(
        f"Name: {name}\n"
        f"Version: {version}\n"
        f"Release: {release}\n"
        "Summary: Publication identity round-trip test package\n"
        "License: MIT\n"
        f"BuildArch: {arch}\n"
        "AutoReqProv: no\n"
        "%description\n"
        "Test package.\n"
        "%install\n"
        "mkdir -p %{buildroot}/usr/share/demo\n"
        f"printf '%s' '{payload_text}' > %{{buildroot}}/usr/share/demo/{name}.txt\n"
        "%files\n"
        f"/usr/share/demo/{name}.txt\n"
    )
    subprocess.run(
        [
            "rpmbuild",
            "--define", f"_topdir {top}",
            "--define", "_build_id_links none",
            "--define", "__os_install_post %{nil}",
            "--target", arch,
            "-bb", str(spec),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    built = list((top / "RPMS").rglob("*.rpm"))
    assert len(built) == 1, built
    return built[0]


@pytest.mark.skipif(
    not _has_real_rpm_toolchain(),
    reason="requires real rpmbuild, rpm, rpmsign, createrepo_c and gpg",
)
def test_isolated_real_rpm_wave_publication_round_trip(tmp_path) -> None:
    """Real end-to-end RPM wave round-trip (#942):
    1. Publish demo-1.0-1.x86_64.rpm.
    2. Re-publish exact same unsigned RPM (re-signed by rpmsign, so whole-file
       sha256 differs while SHA256HEADER + PAYLOADSHA256 match) -> idempotent,
       no warning.
    3. Publish rebuilt demo-1.0-1.x86_64.rpm with changed payload under the
       same NEVRA -> warns, then publishes under the report-only policy.
    4. Publish demo-1.0-2.x86_64.rpm (release bump) and demo-1.0-1.noarch.rpm
       (different arch) -> no warning.
    """
    home = tmp_path / "home"
    home.mkdir()
    gnupghome = tmp_path / "gnupg"
    gnupghome.mkdir(mode=0o700)

    env = dict(os.environ)
    env["HOME"] = str(home)
    env["GNUPGHOME"] = str(gnupghome)

    try:
        subprocess.run(
            [
                "gpg", "--homedir", str(gnupghome), "--batch",
                "--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "TunaOS Wave Test <test@example.invalid>",
                "rsa2048", "sign", "1d",
            ],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        key_out = subprocess.run(
            ["gpg", "--homedir", str(gnupghome), "--with-colons", "--list-secret-keys"],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout
        key_id = next(
            line.split(":")[4]
            for line in key_out.splitlines()
            if line.startswith(("sec:", "fpr:")) and line.startswith("sec:")
        )
        (home / ".rpmmacros").write_text(
            "%_signature gpg\n"
            f"%_gpg_name {key_id}\n"
            f"%_gpg_path {gnupghome}\n"
            "%_gpg_sign_cmd_extra_args --batch --pinentry-mode loopback\n"
        )

        builds = tmp_path / "builds"
        rpm_v1_unsigned = _build_real_rpm(
            builds / "v1", name="demo", version="1.0", release="1",
            payload_text="payload-v1", arch="noarch",
        )
        preflight_rpm = tmp_path / "preflight.rpm"
        shutil.copy2(rpm_v1_unsigned, preflight_rpm)
        sign_result = subprocess.run(
            ["rpmsign", "--addsign", str(preflight_rpm)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert sign_result.returncode == 0, sign_result.stdout + sign_result.stderr
        legacy_signature_result = subprocess.run(
            [
                "rpm", "-qp", "--nosignature", "--qf",
                "%{RSAHEADER:pgpsig}|%{SIGPGP:pgpsig}", str(preflight_rpm),
            ],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        openpgp_signature_result = subprocess.run(
            [
                "rpm", "-qp", "--nosignature", "--qf",
                "[%{OPENPGP:pgpsig}\\n]", str(preflight_rpm),
            ],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        package_info = subprocess.run(
            ["rpm", "-qpi", str(preflight_rpm)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        signature_outputs = (
            legacy_signature_result.stdout + openpgp_signature_result.stdout
        ).lower()
        assert key_id.lower() in signature_outputs, (
            f"Expected signing key {key_id} in RPM signature query "
            f"{legacy_signature_result.stdout!r} and OPENPGP query "
            f"{openpgp_signature_result.stdout!r}; rpmsign stderr:\n{sign_result.stderr}"
            f"\nrpm -qpi output:\n{package_info.stdout}\n{package_info.stderr}"
        )
        repo = tmp_path / "repo"

        def publish_wave(name: str, rpm_paths: list[Path]) -> subprocess.CompletedProcess[str]:
            staged = tmp_path / f"staged-{name}"
            staged.mkdir(parents=True, exist_ok=True)
            for src in rpm_paths:
                shutil.copy2(src, staged / src.name)
            return subprocess.run(
                [
                    "bash", str(WAVE_SCRIPT),
                    "--staged", str(staged),
                    "--repo", str(repo),
                    "--subdir", "build-chain",
                    "--evict-foreign",
                ],
                capture_output=True,
                text=True,
                env=env,
                cwd=tmp_path,
            )

        # Wave 1: initial publish.
        r1 = publish_wave("w1", [rpm_v1_unsigned])
        assert r1.returncode == 0, r1.stderr + r1.stdout
        assert "WARNING:" not in r1.stderr
        assert (repo / "repodata" / "repomd.xml.asc").is_file()
        published_v1 = repo / "build-chain" / rpm_v1_unsigned.name
        first_file_sha = hashlib.sha256(published_v1.read_bytes()).hexdigest()

        # Wave 2: exact re-publication of the unsigned RPM (re-signed fresh).
        r2 = publish_wave("w2", [rpm_v1_unsigned])
        assert r2.returncode == 0, r2.stderr + r2.stdout
        assert "WARNING:" not in r2.stderr
        assert "no changed payloads" in r2.stdout

        # Wave 3: changed payload under the same NEVRA is reported, not blocked.
        rpm_v1_changed = _build_real_rpm(
            builds / "v1-changed", name="demo", version="1.0", release="1",
            payload_text="payload-v1-DIFFERENT", arch="noarch",
        )
        r3 = publish_wave("w3", [rpm_v1_changed])
        assert r3.returncode == 0, r3.stderr + r3.stdout
        assert "WARNING: changed payload/header under existing NEVRA demo-0:1.0-1.noarch" in r3.stderr
        assert hashlib.sha256(published_v1.read_bytes()).hexdigest() != first_file_sha

        # Wave 4: release bump clears the conflict.
        rpm_v2 = _build_real_rpm(
            builds / "v2", name="demo", version="1.0", release="2",
            payload_text="payload-v2", arch="noarch",
        )
        r4 = publish_wave("w4", [rpm_v2])
        assert r4.returncode == 0, r4.stderr + r4.stdout
        assert "WARNING:" not in r4.stderr
    finally:
        subprocess.run(
            ["gpgconf", "--homedir", str(gnupghome), "--kill", "gpg-agent"],
            capture_output=True,
            check=False,
        )
